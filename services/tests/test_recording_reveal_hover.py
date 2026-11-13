"""Root-cause capture for hover-revealed submenus.

The recorder drops hover as noise, so a click on a leaf inside a hover-opened
submenu recorded ONLY the click and replay (submenu collapsed) couldn't find it.
Fix: at click time the recorder emits the reveal-hover chain (tags ['reveal']) so
replay re-opens the submenu deterministically. These tests pin the Python side:
the noise filter KEEPS a reveal-hover (drops an incidental one), the step schema
accepts ``action: hover``, and the description is friendly.
"""
import asyncio

import jsonschema
import pytest

from services.runtime.recording_engine import (
    BrowserRecorder,
    _make_description,
)
from services.runtime.skill_types._schemas import RECORDED_STEPS_ARRAY_SCHEMA


def _recorder():
    # stop() only touches self._steps / self._started — a None page is fine.
    return BrowserRecorder(page=_FakePage(), recording_id="rec_x", tenant_id="t", worker_id="a")


class _FakePage:
    """Minimal stand-in — BrowserRecorder.stop() never touches the page."""
    class _Ctx:
        pages = []
    context = _Ctx()


def test_stop_keeps_reveal_hover_drops_incidental():
    r = _recorder()
    r._steps = [
        {"action": "navigate", "url": "https://x/", "selectors": []},
        {"action": "hover", "selectors": [{"strategy": "text", "value": "Báo Cáo"}]},  # incidental → dropped
        {"action": "hover", "selectors": [{"strategy": "text", "value": "Báo Cáo"}], "tags": ["reveal"]},  # kept
        {"action": "scroll"},  # noise → dropped
        {"action": "click", "selectors": [{"strategy": "text", "value": "Báo Cáo Quỹ"}]},
    ]
    steps = asyncio.get_event_loop().run_until_complete(r.stop())
    actions = [s["action"] for s in steps]
    assert actions == ["navigate", "hover", "click"]  # only the reveal-tagged hover survived
    assert steps[1]["tags"] == ["reveal"]
    assert [s["seq"] for s in steps] == [0, 1, 2]  # renumbered contiguously


def test_schema_accepts_hover_step():
    steps = [
        {"seq": 0, "action": "hover", "selectors": [{"strategy": "text", "value": "Báo Cáo"}], "tags": ["reveal"]},
        {"seq": 1, "action": "click", "selectors": [{"strategy": "text", "value": "Báo Cáo Quỹ"}]},
    ]
    jsonschema.validate(steps, RECORDED_STEPS_ARRAY_SCHEMA)  # must not raise


def test_hover_description_friendly():
    assert "menu" in _make_description("hover", "Báo Cáo", None).lower()
    assert _make_description("hover", "", None)  # non-empty default
