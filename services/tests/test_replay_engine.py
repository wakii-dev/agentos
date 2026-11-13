"""Tests for replay engine — Stage 2 D2."""
from __future__ import annotations

import re
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from services.runtime.replay_engine import (
    replay,
    ReplayResult,
    SelectorNotFound,
    _substitute,
    _resolve_locator,
    _date_candidates,
    _parse_date_flexible,
    _diagnose_download_failure,
)


def _make_locator(*, visible: bool = True, enabled: bool = True) -> AsyncMock:
    """A single candidate element mock."""
    loc = AsyncMock()
    loc.is_visible = AsyncMock(return_value=visible)
    loc.is_enabled = AsyncMock(return_value=enabled)
    loc.wait_for = AsyncMock()
    loc.click = AsyncMock()
    loc.fill = AsyncMock()
    loc.select_option = AsyncMock()
    loc.get_attribute = AsyncMock(return_value=None)
    loc.press = AsyncMock()
    return loc


def _make_group(candidates: list) -> MagicMock:
    """A locator group mock supporting count()/nth()/first, like a Playwright
    locator that may resolve to multiple elements."""
    group = MagicMock()
    group.count = AsyncMock(return_value=len(candidates))
    group.nth = MagicMock(side_effect=lambda i: candidates[i])
    group.first = candidates[0] if candidates else _make_locator()
    return group


@pytest.fixture(autouse=True)
def _fast_selector_timeouts(monkeypatch):
    """Honor the steps' declared ``timeout_seconds: 1`` budget for selector
    resolution.

    ``replay_engine.replay`` floors every per-step timeout to
    ``settings.replay_step_timeout_s`` (default 60 s — added in c179b8e to
    survive 20-40 min legacy-portal exports). ``_pick_actionable`` then POLLS a
    non-matching selector for that *entire* floor before giving up, so a
    fallback test with K failing strategies blocks ~60 s × K (measured: the
    2-selector ``test_all_strategies_fail`` took 120 s alone). That multi-minute
    wall-time is what makes these tests flake under ``-n auto --dist loadgroup``
    (they pile onto one loadgroup worker and blow past xdist's slow-test budget)
    while passing in isolation. Lowering the floors to ~1 s makes resolution give
    up promptly — the tests still verify the exact fallback ORDER and the final
    ``SelectorNotFound``; only the dead polling time is removed (no production
    code change; the real 60 s floor stays for live portals)."""
    from services.api.config import settings
    monkeypatch.setattr(settings, "replay_step_timeout_s", 1, raising=False)
    monkeypatch.setattr(settings, "replay_nav_timeout_s", 1, raising=False)
    yield


@pytest.fixture
def mock_page():
    """Mock Playwright page with locator support."""
    page = AsyncMock()
    page.context = MagicMock()
    page.context.on = MagicMock()
    page.context.add_cookies = AsyncMock()
    page.on = MagicMock()
    page.goto = AsyncMock()
    page.screenshot = AsyncMock(return_value=b"fake_png")

    # Default group resolving to one visible+enabled element
    group = _make_group([_make_locator()])
    page.get_by_test_id = MagicMock(return_value=group)
    page.get_by_label = MagicMock(return_value=group)
    page.get_by_role = MagicMock(return_value=group)
    page.get_by_text = MagicMock(return_value=group)
    page.locator = MagicMock(return_value=group)
    return page


@pytest.fixture
def sample_steps():
    return [
        {"seq": 0, "action": "navigate", "selectors": [], "url": "https://portal.example.com", "value": None, "timeout_seconds": 30},
        {"seq": 1, "action": "click", "selectors": [{"strategy": "data-testid", "value": "login-btn"}], "value": None, "timeout_seconds": 30},
        {"seq": 2, "action": "input", "selectors": [{"strategy": "aria-label", "value": "Username"}], "value": "admin", "timeout_seconds": 30},
        {"seq": 3, "action": "click", "selectors": [{"strategy": "text", "value": "Submit"}], "value": None, "timeout_seconds": 30},
    ]


@pytest.mark.asyncio
async def test_replay_happy_path(mock_page, sample_steps):
    result = await replay(mock_page, sample_steps)
    assert result.status == "success"
    assert result.steps_completed == 4
    assert result.total_steps == 4
    assert result.duration_ms >= 0


@pytest.mark.asyncio
async def test_replay_applies_cookies(mock_page, sample_steps):
    cookies = [{"name": "sid", "value": "abc", "domain": ".example.com", "path": "/"}]
    await replay(mock_page, sample_steps, session_cookies=cookies)
    mock_page.context.add_cookies.assert_called_once_with(cookies)


@pytest.mark.asyncio
async def test_replay_session_phase_end(mock_page, sample_steps):
    result = await replay(mock_page, sample_steps, session_phase_end=2)
    # Should only run steps with seq >= 2 (steps 2 and 3)
    assert result.steps_completed == 2
    assert result.total_steps == 2


@pytest.mark.asyncio
async def test_replay_skips_login_phase_boundary_marker(mock_page):
    """The ``__login_phase_end`` annotation (no selectors) must be skipped, never
    replayed as an action — otherwise the generic handler resolves nothing and
    raises SelectorNotFound. Reachable when a recording still carries the marker
    (only stopped / re-detected, not StepEditor-saved) and session_phase_end lands
    at-or-before the marker's seq."""
    steps = [
        {"seq": 0, "action": "__login_phase_end", "selectors": [], "value": None,
         "tags": ["login_boundary"], "timeout_seconds": 0},
        {"seq": 1, "action": "click", "selectors": [{"strategy": "data-testid", "value": "go"}],
         "value": None, "timeout_seconds": 30},
    ]
    # session_phase_end == 0 includes the marker's seq — it must be dropped, not run.
    result = await replay(mock_page, steps, session_phase_end=0)
    assert result.status == "success"
    assert result.total_steps == 1      # marker excluded from the run set
    assert result.steps_completed == 1  # only the real click executed


@pytest.mark.asyncio
async def test_replay_placeholder_substitution(mock_page):
    steps = [
        {"seq": 0, "action": "navigate", "selectors": [], "url": "https://{{runtime.host}}/page", "value": None, "timeout_seconds": 30},
    ]
    await replay(mock_page, steps, dynamic_params={"host": "portal.vn"})
    mock_page.goto.assert_called_once()
    call_url = mock_page.goto.call_args[0][0]
    assert "portal.vn" in call_url


@pytest.mark.asyncio
async def test_replay_credentials_placeholder_raises(mock_page):
    steps = [
        {"seq": 0, "action": "input", "selectors": [{"strategy": "css", "value": "#pass"}], "value": "{{credentials.password}}", "timeout_seconds": 30},
    ]
    with pytest.raises(ValueError, match="credentials.*not supported"):
        await replay(mock_page, steps)


@pytest.mark.asyncio
async def test_replay_selector_not_found(mock_page):
    # Make all selectors resolve to a group with no visible element
    empty_group = _make_group([_make_locator(visible=False)])
    mock_page.get_by_test_id = MagicMock(return_value=empty_group)
    mock_page.get_by_label = MagicMock(return_value=empty_group)
    mock_page.get_by_role = MagicMock(return_value=empty_group)
    mock_page.get_by_text = MagicMock(return_value=empty_group)
    mock_page.locator = MagicMock(return_value=empty_group)

    steps = [
        {"seq": 0, "action": "click", "selectors": [{"strategy": "css", "value": "#missing"}], "value": None, "timeout_seconds": 1},
    ]
    with pytest.raises(SelectorNotFound) as exc_info:
        await replay(mock_page, steps)
    assert exc_info.value.step_seq == 0


@pytest.mark.asyncio
async def test_replay_selector_fallback(mock_page):
    """Primary selector fails, secondary succeeds."""
    good_loc = _make_locator()
    mock_page.get_by_test_id = MagicMock(return_value=_make_group([_make_locator(visible=False)]))
    mock_page.get_by_label = MagicMock(return_value=_make_group([good_loc]))

    steps = [
        {"seq": 0, "action": "click", "selectors": [
            {"strategy": "data-testid", "value": "gone"},
            {"strategy": "aria-label", "value": "Submit"},
        ], "value": None, "timeout_seconds": 1},
    ]
    result = await replay(mock_page, steps)
    assert result.status == "success"
    good_loc.click.assert_called_once()


@pytest.mark.asyncio
async def test_resolve_locator_prefers_enabled():
    """Among ambiguous matches (e.g. a portal toolbar of identically-classed
    icon buttons), a click must target the visible+enabled one — not .first,
    which may be a permanently-disabled sibling. Reproduces the CQT export
    button bug where 3 of 4 buttons are disabled."""
    cands = [
        _make_locator(visible=True, enabled=False),
        _make_locator(visible=True, enabled=False),
        _make_locator(visible=True, enabled=True),   # the real export button
        _make_locator(visible=True, enabled=False),
    ]
    page = MagicMock()
    page.locator = MagicMock(return_value=_make_group(cands))
    loc, strat = await _resolve_locator(
        page, [{"strategy": "css", "value": ".toolbar-btn"}], 5000, prefer_enabled=True
    )
    assert loc is cands[2]
    assert strat == "css"


@pytest.mark.asyncio
async def test_resolve_locator_first_visible_for_non_click():
    """Non-click actions (input/select) take the first visible match and ignore
    enabled-state, skipping hidden siblings."""
    cands = [
        _make_locator(visible=False, enabled=True),
        _make_locator(visible=True, enabled=False),
    ]
    page = MagicMock()
    page.locator = MagicMock(return_value=_make_group(cands))
    loc, strat = await _resolve_locator(
        page, [{"strategy": "css", "value": ".field"}], 5000, prefer_enabled=False
    )
    assert loc is cands[1]


@pytest.mark.asyncio
async def test_resolve_locator_falls_back_to_visible_when_none_enabled():
    """If a click target has no enabled match within the timeout, fall back to
    the first visible one (so the click itself surfaces the real error)."""
    cands = [_make_locator(visible=True, enabled=False)]
    page = MagicMock()
    page.locator = MagicMock(return_value=_make_group(cands))
    loc, _ = await _resolve_locator(
        page, [{"strategy": "css", "value": ".btn"}], 1000, prefer_enabled=True
    )
    assert loc is cands[0]


def test_substitute_runtime():
    assert _substitute("Hello {{runtime.name}}", {"name": "World"}) == "Hello World"
    assert _substitute(None, {}) is None
    assert _substitute("no placeholders", {}) == "no placeholders"


def test_substitute_missing_param():
    with pytest.raises(ValueError, match="Missing dynamic_param"):
        _substitute("{{runtime.missing}}", {})


def test_substitute_credentials_raises():
    with pytest.raises(ValueError, match="credentials"):
        _substitute("{{credentials.secret}}", {})


@pytest.mark.asyncio
async def test_replay_wait_manual_skipped(mock_page):
    """When the human_inbox backend is unavailable, a wait_manual step is
    skipped gracefully rather than failing the run."""
    steps = [
        {"seq": 0, "action": "wait_manual", "selectors": [], "value": None, "timeout_seconds": 30},
    ]
    # Force the ImportError graceful-skip path (no human-in-the-loop backend).
    with patch.dict("sys.modules", {"services.runtime.human_inbox": None}):
        result = await replay(mock_page, steps)
    assert result.status == "success"
    assert result.steps_completed == 1


# ============================================================
# D2.1 — Selector Resilience Tests
# ============================================================


class TestSelectorResilience:
    """Verify selector fallback priority: data-testid → aria-label → role-name → text → css."""

    @pytest.mark.asyncio
    async def test_primary_data_testid_missing_falls_back_to_aria_label(self):
        """data-testid fails, aria-label succeeds."""
        page = AsyncMock()
        page.context = AsyncMock()
        page.context.on = MagicMock()
        page.on = MagicMock()
        page.context.add_cookies = AsyncMock()

        good_loc = _make_locator()
        page.get_by_test_id = MagicMock(return_value=_make_group([_make_locator(visible=False)]))
        page.get_by_label = MagicMock(return_value=_make_group([good_loc]))
        # Sync locator (real page.locator() is sync) so the post-click settle's
        # loading-indicator lookup doesn't leak an un-awaited coroutine (TD-0034).
        page.locator = MagicMock(return_value=_make_group([_make_locator(visible=False)]))

        steps = [{"seq": 0, "action": "click", "selectors": [
            {"strategy": "data-testid", "value": "submit-btn"},
            {"strategy": "aria-label", "value": "Submit form"},
        ], "value": None, "timeout_seconds": 1}]

        result = await replay(page, steps)
        assert result.status == "success"
        good_loc.click.assert_called_once()

    @pytest.mark.asyncio
    async def test_aria_missing_falls_back_to_role_name(self):
        """aria-label fails, role-name succeeds."""
        page = AsyncMock()
        page.context = AsyncMock()
        page.context.on = MagicMock()
        page.on = MagicMock()
        page.context.add_cookies = AsyncMock()

        good_loc = _make_locator()
        page.get_by_test_id = MagicMock(return_value=_make_group([_make_locator(visible=False)]))
        page.get_by_label = MagicMock(return_value=_make_group([_make_locator(visible=False)]))
        page.get_by_role = MagicMock(return_value=_make_group([good_loc]))
        # Sync locator (see note above) so the post-click settle doesn't leak a coroutine.
        page.locator = MagicMock(return_value=_make_group([_make_locator(visible=False)]))

        steps = [{"seq": 0, "action": "click", "selectors": [
            {"strategy": "data-testid", "value": "gone"},
            {"strategy": "aria-label", "value": "Gone too"},
            {"strategy": "role-name", "value": "button=Submit"},
        ], "value": None, "timeout_seconds": 1}]

        result = await replay(page, steps)
        assert result.status == "success"
        page.get_by_role.assert_called_once_with("button", name="Submit")

    @pytest.mark.asyncio
    async def test_text_fallback(self):
        """Only text strategy works."""
        page = AsyncMock()
        page.context = AsyncMock()
        page.context.on = MagicMock()
        page.on = MagicMock()
        page.context.add_cookies = AsyncMock()

        good_loc = _make_locator()
        page.get_by_test_id = MagicMock(return_value=_make_group([_make_locator(visible=False)]))
        page.get_by_label = MagicMock(return_value=_make_group([_make_locator(visible=False)]))
        page.get_by_role = MagicMock(return_value=_make_group([_make_locator(visible=False)]))
        page.get_by_text = MagicMock(return_value=_make_group([good_loc]))
        # Sync locator (see note above) so the post-click settle doesn't leak a coroutine.
        page.locator = MagicMock(return_value=_make_group([_make_locator(visible=False)]))

        steps = [{"seq": 0, "action": "click", "selectors": [
            {"strategy": "data-testid", "value": "x"},
            {"strategy": "aria-label", "value": "x"},
            {"strategy": "role-name", "value": "button=x"},
            {"strategy": "text", "value": "Đăng nhập"},
        ], "value": None, "timeout_seconds": 1}]

        result = await replay(page, steps)
        assert result.status == "success"
        page.get_by_text.assert_called_once_with("Đăng nhập", exact=False)

    @pytest.mark.asyncio
    async def test_css_fallback(self):
        """Only css selector works."""
        page = AsyncMock()
        page.context = AsyncMock()
        page.context.on = MagicMock()
        page.on = MagicMock()
        page.context.add_cookies = AsyncMock()

        good_loc = _make_locator()
        page.get_by_test_id = MagicMock(return_value=_make_group([_make_locator(visible=False)]))
        page.get_by_label = MagicMock(return_value=_make_group([_make_locator(visible=False)]))
        page.get_by_role = MagicMock(return_value=_make_group([_make_locator(visible=False)]))
        page.get_by_text = MagicMock(return_value=_make_group([_make_locator(visible=False)]))
        page.locator = MagicMock(return_value=_make_group([good_loc]))

        steps = [{"seq": 0, "action": "click", "selectors": [
            {"strategy": "data-testid", "value": "x"},
            {"strategy": "aria-label", "value": "x"},
            {"strategy": "role-name", "value": "button=x"},
            {"strategy": "text", "value": "x"},
            {"strategy": "css", "value": "#submit-btn"},
        ], "value": None, "timeout_seconds": 1}]

        result = await replay(page, steps)
        assert result.status == "success"
        # CSS is the only working strategy → resolution calls page.locator("#submit-btn")
        # as its FIRST locator call. (TD-0034: a post-click settle may add a later
        # page.locator(<loading-indicator>) call, so assert the resolution call
        # specifically rather than pinning the TOTAL locator call count.)
        page.locator.assert_any_call("#submit-btn")
        assert page.locator.call_args_list[0].args == ("#submit-btn",)

    @pytest.mark.asyncio
    async def test_all_strategies_fail_raises_selector_not_found(self):
        """All strategies fail → SelectorNotFound with screenshot_url."""
        page = AsyncMock()
        page.context = AsyncMock()
        page.context.on = MagicMock()
        page.on = MagicMock()
        page.context.add_cookies = AsyncMock()
        page.screenshot = AsyncMock(return_value=b"png")

        page.get_by_test_id = MagicMock(return_value=_make_group([_make_locator(visible=False)]))
        page.get_by_label = MagicMock(return_value=_make_group([_make_locator(visible=False)]))
        page.get_by_role = MagicMock(return_value=_make_group([_make_locator(visible=False)]))
        page.get_by_text = MagicMock(return_value=_make_group([_make_locator(visible=False)]))
        page.locator = MagicMock(return_value=_make_group([_make_locator(visible=False)]))

        minio = MagicMock()
        minio.upload = MagicMock(return_value="screenshots/fail_step_0.png")

        steps = [{"seq": 0, "action": "click", "selectors": [
            {"strategy": "data-testid", "value": "x"},
            {"strategy": "css", "value": "#x"},
        ], "value": None, "timeout_seconds": 1}]

        with pytest.raises(SelectorNotFound) as exc_info:
            await replay(page, steps, minio_writer=minio)
        assert exc_info.value.step_seq == 0
        assert exc_info.value.screenshot_url == "screenshots/fail_step_0.png"


# ============================================================
# ============================================================
# Generic multi-format date-commit + fail-loud + screenshot-on-any-failure
# (root cause of report_frt: the portal RangePicker parses ONLY YYYY-MM-DD but
#  the run injected 30/06/2026 (dd/mm/yyyy) -> Ant discarded it on Enter -> empty
#  date -> blocked search -> misleading downstream 'not visible'. The engine now
#  retries the parsed date across formats until one commits.)
# ============================================================


def _date_page(*, input_values=None, iso_only=False, readonly=None):
    """iso_only models a picker that commits ONLY an ISO (YYYY-MM-DD) typed value."""
    state = {"typed": ""}
    loc = AsyncMock()
    loc.is_visible = AsyncMock(return_value=True); loc.is_enabled = AsyncMock(return_value=True)
    loc.wait_for = AsyncMock(); loc.click = AsyncMock(); loc.fill = AsyncMock(); loc.press = AsyncMock()
    loc.get_attribute = AsyncMock(return_value=readonly)
    if iso_only:
        async def _iv(*a, **k):
            t = state["typed"]
            return t if re.match(r"^\d{4}-\d{2}-\d{2}$", t or "") else ""
        loc.input_value = AsyncMock(side_effect=_iv)
    else:
        loc.input_value = AsyncMock(side_effect=list(input_values or []))
    group = _make_group([loc])
    page = AsyncMock()
    page.context = MagicMock(); page.context.on = MagicMock(); page.context.add_cookies = AsyncMock()
    page.on = MagicMock(); page.screenshot = AsyncMock(return_value=b"png"); page.wait_for_timeout = AsyncMock()
    kb = AsyncMock()
    async def _type(v, **k): state["typed"] = (v or "").strip()
    kb.type = AsyncMock(side_effect=_type); kb.press = AsyncMock()
    page.keyboard = kb
    for m in ("get_by_test_id", "get_by_label", "get_by_role", "get_by_text", "locator"):
        setattr(page, m, MagicMock(return_value=group))
    return page, loc


def _date_step(seq=0):
    return {"seq": seq, "action": "input", "tags": ["date_field"],
            "selectors": [{"strategy": "css", "value": "#advanced_search_createDate"}],
            "value": "30/06/2026", "timeout_seconds": 1}


def test_date_candidates_reorders_formats():
    c = _date_candidates("30/06/2026")
    assert c[0] == (None, "30/06/2026")
    assert ("%Y-%m-%d", "2026-06-30") in c  # ISO variant offered for pickers that need it
    assert _parse_date_flexible("2026-06-30").isoformat() == "2026-06-30"
    assert _date_candidates("not a date") == [(None, "not a date")]  # free text unchanged


def test_prefer_fmt_leads_candidates():
    # A cached working format is tried FIRST so a linked range picker's 2nd segment
    # never re-types a format that would reset the already-committed 1st segment.
    c = _date_candidates("30/06/2026", prefer_fmt="%Y-%m-%d")
    assert c[0] == ("%Y-%m-%d", "2026-06-30")


@pytest.mark.asyncio
async def test_two_date_fields_reuse_committed_format():
    # from + to on an ISO-only picker: both commit; the 2nd reuses the cached format.
    page, loc = _date_page(iso_only=True)
    steps = [dict(_date_step(4)), dict(_date_step(5))]
    steps[1]["selectors"] = [{"strategy": "css", "value": "#to_date"}]
    result = await replay(page, steps)
    assert result.status == "success" and result.steps_completed == 2
    # Prove the CACHE wired through: step4 commits ISO (after trying raw dd/mm once),
    # so step5 must LEAD with the cached ISO and NEVER re-type the dd/mm that resets
    # the range. Without the fix, step5 would re-type '30/06/2026' → count == 2.
    typed = [c.args[0] for c in page.keyboard.type.call_args_list]
    assert typed.count("30/06/2026") == 1  # only step4 tried the corrupting format
    assert typed[-1] == "2026-06-30"        # step5 led with (and committed) cached ISO


@pytest.mark.asyncio
async def test_date_commits_first_format():
    page, loc = _date_page(input_values=["30/06/2026", "30/06/2026"])
    result = await replay(page, [_date_step()])
    assert result.status == "success" and result.steps_completed == 1
    page.keyboard.type.assert_called()


@pytest.mark.asyncio
async def test_format_mismatch_retries_iso_and_commits():
    page, loc = _date_page(iso_only=True)
    result = await replay(page, [_date_step()])
    assert result.status == "success" and result.steps_completed == 1
    typed = [c.args[0] for c in page.keyboard.type.call_args_list]
    assert "30/06/2026" in typed and "2026-06-30" in typed


@pytest.mark.asyncio
async def test_date_uncommitted_fails_loud_at_the_date_step_with_screenshot():
    page, loc = _date_page()
    loc.input_value = AsyncMock(return_value="")
    minio = MagicMock(); minio.upload = MagicMock(return_value="tests/fail_step_0.png")
    result = await replay(page, [_date_step()], minio_writer=minio)
    assert result.status == "failed" and result.failed_step_seq == 0
    assert "ngày" in result.error.lower() or "30/06/2026" in result.error
    assert result.screenshots == [{"step_seq": 0, "minio_key": "tests/fail_step_0.png"}]


@pytest.mark.asyncio
async def test_generic_step_failure_captures_screenshot():
    loc = _make_locator()
    loc.click = AsyncMock(side_effect=Exception("Element is not visible"))
    group = _make_group([loc])
    page = AsyncMock()
    page.context = MagicMock(); page.context.on = MagicMock(); page.context.add_cookies = AsyncMock()
    page.on = MagicMock(); page.screenshot = AsyncMock(return_value=b"png"); page.wait_for_timeout = AsyncMock()
    page.locator = MagicMock(return_value=group); page.get_by_text = MagicMock(return_value=group)
    minio = MagicMock(); minio.upload = MagicMock(return_value="tests/fail_step_0.png")
    steps = [{"seq": 0, "action": "click",
              "selectors": [{"strategy": "css", "value": "#export"}],
              "value": None, "timeout_seconds": 1}]
    result = await replay(page, steps, minio_writer=minio)
    assert result.status == "failed" and result.failed_step_seq == 0
    assert result.screenshots == [{"step_seq": 0, "minio_key": "tests/fail_step_0.png"}]


# ============================================================
# Generic click-to-expand reveal for collapsed disclosures + fail-loud instead
# of blind-clicking a hidden fallback (root cause of report_frt seq-16: the
# resolve fell back to _resolve_present().first — a hidden <span> — and the
# engine blind-clicked it → misleading "Element is not visible" on the span).
# ============================================================


@pytest.mark.asyncio
async def test_reveal_collapsed_ancestors_clicks_disclosure_triggers():
    """A hidden target inside a collapsed CLICK-disclosure (accordion/tab/details):
    the reveal tags each disclosure trigger on the path and CLICKS them outermost-first
    so the target becomes visible — the click-side twin of the hover-menu reveal."""
    from services.runtime.replay_engine import _reveal_collapsed_ancestors
    loc = AsyncMock()
    loc.is_visible = AsyncMock(return_value=False)   # hidden → reveal must run
    loc.evaluate = AsyncMock(return_value=2)          # 2 collapsed disclosures on the path
    trig = AsyncMock(); trig.click = AsyncMock(); trig.evaluate = AsyncMock()
    group = MagicMock(); group.first = trig
    page = AsyncMock()
    page.locator = MagicMock(return_value=group)
    page.wait_for_timeout = AsyncMock()
    await _reveal_collapsed_ancestors(page, loc, 5000)
    assert trig.click.await_count == 2  # both disclosures opened
    assert page.locator.call_args_list[0].args[0] == '[data-aops-expand="0"]'
    assert page.locator.call_args_list[1].args[0] == '[data-aops-expand="1"]'


@pytest.mark.asyncio
async def test_reveal_collapsed_ancestors_noop_when_visible():
    """Already-visible target → no DOM walk, no trigger clicks (cheap no-op)."""
    from services.runtime.replay_engine import _reveal_collapsed_ancestors
    loc = AsyncMock(); loc.is_visible = AsyncMock(return_value=True); loc.evaluate = AsyncMock()
    page = AsyncMock(); page.locator = MagicMock(); page.wait_for_timeout = AsyncMock()
    await _reveal_collapsed_ancestors(page, loc, 5000)
    loc.evaluate.assert_not_called()
    page.locator.assert_not_called()


@pytest.mark.asyncio
async def test_present_but_hidden_fails_loud_and_never_blind_clicks():
    """When the recorded target EXISTS but never becomes visible (report_frt seq-16:
    the 'Xuất Excel' button hidden until search results render), the engine must NOT
    blind-click the hidden fallback (the old ``loc = hidden`` → misleading "not visible
    on <span>"). It must fail loud with a specific reason + screenshot, and never click
    the hidden node."""
    hidden = AsyncMock()
    hidden.is_visible = AsyncMock(return_value=False)  # never visible
    hidden.is_enabled = AsyncMock(return_value=True)
    hidden.count = AsyncMock(return_value=1)            # present in the DOM
    hidden.evaluate = AsyncMock(return_value=0)         # no collapsed disclosure to open
    hidden.click = AsyncMock()
    hidden.hover = AsyncMock()
    hidden.scroll_into_view_if_needed = AsyncMock()
    hidden.get_attribute = AsyncMock(return_value=None)
    group = _make_group([hidden])
    page = AsyncMock()
    page.context = MagicMock(); page.context.on = MagicMock(); page.context.add_cookies = AsyncMock()
    page.on = MagicMock(); page.screenshot = AsyncMock(return_value=b"png"); page.wait_for_timeout = AsyncMock()
    page.evaluate = AsyncMock(return_value={"empty": True, "toast": ""})
    for m in ("get_by_test_id", "get_by_label", "get_by_role", "get_by_text", "locator"):
        setattr(page, m, MagicMock(return_value=group))
    minio = MagicMock(); minio.upload = MagicMock(return_value="tests/fail_step_0.png")
    steps = [{"seq": 0, "action": "click",
              "selectors": [{"strategy": "text", "value": "Xuất Excel"},
                            {"strategy": "css", "value": "button.btn-success"}],
              "value": None, "timeout_seconds": 1}]
    with pytest.raises(SelectorNotFound) as exc_info:
        await replay(page, steps, minio_writer=minio)
    assert exc_info.value.step_seq == 0
    # Clear, actionable reason (not a raw Playwright click error), naming the element.
    assert exc_info.value.reason and "Xuất Excel" in exc_info.value.reason
    assert "hiển thị" in exc_info.value.reason  # "không hiển thị …"
    # The known-hidden node was NEVER clicked (no silent-wrong blind click).
    hidden.click.assert_not_called()


# ============================================================
# D2.2 — Replay Observability Tests
# ============================================================


class TestReplayObservability:
    """Verify OTel spans, metrics, and worker_invocations row creation."""

    @pytest.mark.asyncio
    async def test_replay_emits_otel_spans(self, mock_page, sample_steps):
        """Verify span() is called for each step with correct attributes."""
        spans_recorded = []

        from contextlib import contextmanager

        @contextmanager
        def mock_span(name, **attrs):
            spans_recorded.append({"name": name, "attrs": attrs})
            yield

        with patch("services.runtime.replay_engine.span", mock_span):
            await replay(mock_page, sample_steps)

        assert len(spans_recorded) == 4
        assert spans_recorded[0]["name"] == "replay.step.navigate"
        assert spans_recorded[0]["attrs"]["step.seq"] == 0
        assert spans_recorded[1]["name"] == "replay.step.click"
        assert spans_recorded[1]["attrs"]["step.action"] == "click"

    @pytest.mark.asyncio
    async def test_replay_creates_worker_invocation_row(self, mock_page, sample_steps):
        """Verify INSERT at start and UPDATE at end when store provided."""
        store = MagicMock()
        store.execute = MagicMock()

        await replay(
            mock_page, sample_steps,
            invocation_id="inv-123", worker_id="worker-abc", store=store,
        )

        calls = store.execute.call_args_list
        assert len(calls) == 2
        # INSERT at start
        assert "INSERT INTO worker_invocations" in calls[0][0][0]
        assert calls[0][0][1][0] == "inv-123"
        assert calls[0][0][1][1] == "worker-abc"
        assert calls[0][0][1][2] == "running"
        # UPDATE at end
        assert "UPDATE worker_invocations" in calls[1][0][0]
        # worker_invocations vocabulary is succeeded/failed/denied (TD-0383), not the
        # ReplayResult's own 'success'.
        assert calls[1][0][1][0] == "succeeded"

    @pytest.mark.asyncio
    async def test_replay_metrics_emitted(self, mock_page, sample_steps):
        """Verify counter and histogram are called when meter is available."""
        mock_counter = MagicMock()
        mock_histogram = MagicMock()

        with patch("services.runtime.replay_engine._replay_total", mock_counter), \
             patch("services.runtime.replay_engine._replay_step_duration", mock_histogram):
            await replay(mock_page, sample_steps, worker_id="worker-x")

        mock_counter.add.assert_called_once_with(1, {"status": "success", "worker_id": "worker-x"})
        assert mock_histogram.record.call_count == 4  # one per step


# ── Positional disambiguation: a selector filled twice → two distinct elements ──
@pytest.mark.asyncio
async def test_pick_actionable_occurrence_selects_nth_match():
    from services.runtime.replay_engine import _pick_actionable
    c0, c1 = _make_locator(), _make_locator()
    grp = _make_group([c0, c1])
    assert await _pick_actionable(grp, prefer_enabled=False, timeout_ms=1000, occurrence=0) is c0
    assert await _pick_actionable(grp, prefer_enabled=False, timeout_ms=1000, occurrence=1) is c1


@pytest.mark.asyncio
async def test_replay_two_inputs_same_selector_target_distinct_pickers(mock_page):
    """A from/to date range whose two pickers share ONE class chain: the recording
    clicks+fills the same selector twice. The 2nd fill must target the 2nd picker,
    not overwrite the first (the live CQT 'Từ ngày = date_to' overwrite bug)."""
    from_inp, to_inp = _make_locator(), _make_locator()
    sel = "span.ant-calendar-picker > input"
    mock_page.locator = MagicMock(return_value=_make_group([from_inp, to_inp]))
    steps = [
        {"seq": 0, "action": "click", "selectors": [{"strategy": "css", "value": sel}]},
        {"seq": 1, "action": "input", "value": "{{runtime.date_from}}", "selectors": [{"strategy": "css", "value": sel}]},
        {"seq": 2, "action": "click", "selectors": [{"strategy": "css", "value": sel}]},
        {"seq": 3, "action": "input", "value": "{{runtime.date_to}}", "selectors": [{"strategy": "css", "value": sel}]},
    ]
    res = await replay(mock_page, steps,
                       dynamic_params={"date_from": "27/05/2026", "date_to": "03/06/2026"})
    assert res.status == "success", res.error
    # each picker received exactly one (distinct) value — no overwrite
    from_inp.fill.assert_awaited_once()
    to_inp.fill.assert_awaited_once()
    assert from_inp.fill.await_args.args[0] == "27/05/2026"
    assert to_inp.fill.await_args.args[0] == "03/06/2026"


# ============================================================
# Download fail-fast + OTP/2FA-aware diagnosis (report_frt export is OTP-gated;
# a recorded OTP is always stale on replay → export 401 → no file. Test Run now
# caps the download wait short and explains WHY instead of hanging 90 min.)
# ============================================================


class _RaisingDownloadCM:
    async def __aenter__(self):
        raise Exception("expect_download timeout")
    async def __aexit__(self, *a):
        return False


@pytest.mark.asyncio
async def test_diagnose_download_failure_otp():
    page = AsyncMock()
    page.evaluate = AsyncMock(return_value={"otp": True, "toast": "Lỗi hệ thống",
                                            "modalTitle": "Nhập OTP để xuất Excel"})
    msg = await _diagnose_download_failure(page)
    assert "OTP" in msg


@pytest.mark.asyncio
async def test_diagnose_download_failure_toast_only():
    page = AsyncMock()
    page.evaluate = AsyncMock(return_value={"otp": False, "toast": "Lỗi hệ thống", "modalTitle": ""})
    assert "Lỗi hệ thống" in await _diagnose_download_failure(page)


@pytest.mark.asyncio
async def test_diagnose_download_failure_clean_and_safe():
    page = AsyncMock()
    page.evaluate = AsyncMock(return_value={"otp": False, "toast": "", "modalTitle": ""})
    assert await _diagnose_download_failure(page) == ""
    page.evaluate = AsyncMock(side_effect=Exception("boom"))
    assert await _diagnose_download_failure(page) == ""
    # A torn-down / navigating page can make evaluate return a non-dict (None) —
    # the helper must still not raise (it runs inside a `raise` expression).
    page.evaluate = AsyncMock(return_value=None)
    assert await _diagnose_download_failure(page) == ""


@pytest.mark.asyncio
async def test_download_no_file_fails_fast_with_otp_message(monkeypatch):
    # Cap the step floor so the no-file fallback poll (dl_s = max(step_floor,
    # download_timeout_s)) is short — else this test would burn ~60s in the poll
    # loop. The production Test Run floor is recording_test_run_download_timeout_s.
    from services.api.config import settings as _s
    monkeypatch.setattr(_s, "replay_step_timeout_s", 1, raising=False)
    loc = AsyncMock()
    loc.is_visible = AsyncMock(return_value=True); loc.is_enabled = AsyncMock(return_value=True)
    loc.wait_for = AsyncMock(); loc.click = AsyncMock(); loc.get_attribute = AsyncMock(return_value=None)
    loc.press = AsyncMock()
    group = _make_group([loc])
    page = AsyncMock()
    page.context = MagicMock(); page.context.on = MagicMock(); page.context.add_cookies = AsyncMock()
    page.on = MagicMock(); page.screenshot = AsyncMock(return_value=b"png"); page.wait_for_timeout = AsyncMock()
    page.locator = MagicMock(return_value=group)
    page.expect_download = MagicMock(return_value=_RaisingDownloadCM())
    page.evaluate = AsyncMock(return_value={"otp": True, "toast": "Lỗi hệ thống",
                                            "modalTitle": "Nhập OTP để xuất Excel"})
    minio = MagicMock(); minio.upload = MagicMock(return_value="tests/fail_step_0.png")
    steps = [{"seq": 0, "action": "download",
              "selectors": [{"strategy": "css", "value": "body > a"}],
              "value": None, "timeout_seconds": 1, "filename_pattern": "x.csv"}]
    result = await replay(page, steps, minio_writer=minio, download_timeout_s=1)
    assert result.status == "failed" and result.failed_step_seq == 0
    assert "No download received" in result.error and "OTP" in result.error
    assert result.screenshots == [{"step_seq": 0, "minio_key": "tests/fail_step_0.png"}]
