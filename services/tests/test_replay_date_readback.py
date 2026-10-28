"""TD-0237 — a date field's read-back must BE the requested date, not merely non-empty.

A portal date picker often carries a pre-filled default (today / month start). Before
the fix, replay accepted any non-empty read-back as "committed", so a picker that kept
its default passed and Search/Download fetched data for the WRONG date range (silent-
wrong, Test Run and runtime alike — both go through ``replay()``)."""
from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest

from services.runtime.replay.dates import (
    DATE_READBACK_MISMATCH,
    DateReadbackMismatch,
    _readback_is_date,
    _set_date_value,
)
from services.runtime.replay_engine import replay

DEFAULT = "2026-10-28"  # the portal's pre-filled default date


def _picker(display):
    """A fake date picker. ``display(typed)`` → what the field reads back after the
    replay typed ``typed`` (the default, a re-formatted date, "" …)."""
    state = {"typed": ""}
    loc = AsyncMock()
    loc.is_visible = AsyncMock(return_value=True)
    loc.is_enabled = AsyncMock(return_value=True)
    loc.wait_for = AsyncMock(); loc.click = AsyncMock(); loc.fill = AsyncMock(); loc.press = AsyncMock()
    loc.get_attribute = AsyncMock(return_value=None)

    async def _iv(*a, **k):
        return display(state["typed"])
    loc.input_value = AsyncMock(side_effect=_iv)
    group = MagicMock()
    group.count = AsyncMock(return_value=1)
    group.nth = MagicMock(return_value=loc)
    group.first = loc
    page = AsyncMock()
    page.context = MagicMock(); page.context.on = MagicMock(); page.context.add_cookies = AsyncMock()
    page.on = MagicMock(); page.screenshot = AsyncMock(return_value=b"png"); page.wait_for_timeout = AsyncMock()
    kb = AsyncMock()

    async def _type(v, **k):
        state["typed"] = (v or "").strip()
    kb.type = AsyncMock(side_effect=_type); kb.press = AsyncMock()
    page.keyboard = kb
    for m in ("get_by_test_id", "get_by_label", "get_by_role", "get_by_text", "locator"):
        setattr(page, m, MagicMock(return_value=group))
    return page, loc


def _steps(value="30/06/2026"):
    return [
        {"seq": 3, "action": "input", "tags": ["date_field"],
         "selectors": [{"strategy": "css", "value": "#date_from"}],
         "value": value, "timeout_seconds": 1},
        {"seq": 4, "action": "click",
         "selectors": [{"strategy": "css", "value": "#search"}],
         "value": None, "timeout_seconds": 1},
    ]


def _typed(page):
    return [c.args[0] for c in page.keyboard.type.call_args_list]


@pytest.mark.asyncio
async def test_prefilled_default_date_fails_loud_before_search():
    # The picker ignores every typed format and keeps its default date.
    page, loc = _picker(lambda typed: DEFAULT)
    minio = MagicMock(); minio.upload = MagicMock(return_value="tests/fail_step_3.png")
    result = await replay(page, _steps(), minio_writer=minio)
    assert result.status == "failed" and result.failed_step_seq == 3
    assert DATE_READBACK_MISMATCH in result.error and DEFAULT in result.error
    assert result.steps_completed == 0  # Search (seq 4) never ran on the wrong range
    assert result.screenshots == [{"step_seq": 3, "minio_key": "tests/fail_step_3.png"}]
    # Every supported format was tried before giving up.
    assert {"30/06/2026", "2026-06-30", "30-06-2026", "2026/06/30"} <= set(_typed(page))


@pytest.mark.asyncio
async def test_requested_date_read_back_in_other_display_format_passes():
    # Typed dd/mm/yyyy, the picker re-displays it as ISO — same date ⇒ committed.
    page, loc = _picker(lambda typed: "2026-06-30" if typed == "30/06/2026" else DEFAULT)
    result = await replay(page, _steps())
    assert result.status == "success" and result.steps_completed == 2
    assert _typed(page) == ["30/06/2026"]


@pytest.mark.asyncio
async def test_mismatch_then_second_format_matches_passes():
    # Raw dd/mm leaves the default in place; ISO commits and shows as dd/mm/yyyy.
    page, loc = _picker(lambda typed: "30/06/2026" if typed == "2026-06-30" else DEFAULT)
    result = await replay(page, _steps())
    assert result.status == "success" and result.steps_completed == 2
    assert _typed(page) == ["30/06/2026", "2026-06-30"]


@pytest.mark.asyncio
async def test_set_date_value_raises_mismatch_and_clears_field():
    page, loc = _picker(lambda typed: DEFAULT)
    with pytest.raises(DateReadbackMismatch) as ei:
        await _set_date_value(page, loc, "30/06/2026", 1000)
    assert ei.value.code == DATE_READBACK_MISMATCH and ei.value.read_back == [DEFAULT]
    loc.fill.assert_any_call("", timeout=1000)  # wrong value not left in the portal field


@pytest.mark.asyncio
async def test_empty_read_back_keeps_existing_uncommitted_contract():
    page, loc = _picker(lambda typed: "")
    assert await _set_date_value(page, loc, "30/06/2026", 1000) == ("", None)


@pytest.mark.asyncio
async def test_free_text_value_keeps_non_empty_rule():
    # Not a date ⇒ nothing to compare; the non-empty read-back still commits.
    page, loc = _picker(lambda typed: typed)
    assert await _set_date_value(page, loc, "Quý 2", 1000) == ("Quý 2", None)


def test_readback_is_date_semantics():
    june5 = date(2026, 6, 5)
    # Typed format disambiguates dd/mm vs mm/dd.
    assert _readback_is_date("06/05/2026", june5, "%m/%d/%Y")
    assert not _readback_is_date("06/05/2026", june5, "%d/%m/%Y")
    # Re-displayed in another format; datetime picker's trailing time ignored.
    assert _readback_is_date("2026-06-05", june5, "%d/%m/%Y")
    assert _readback_is_date("05/06/2026 00:00:00", june5, "%Y-%m-%d")
    # Different, unparseable, or empty ⇒ not the requested date.
    assert not _readback_is_date(DEFAULT, june5, "%Y-%m-%d")
    assert not _readback_is_date("5 thg 6", june5, None)
    assert not _readback_is_date("", june5, None)
