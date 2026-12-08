"""Shared fixture for the ``kb_calc`` test modules (#2871). No test lives here.

Showing a ``kb_calc`` total is switched OFF by default (owner 2026-12-09,
``AGENTOS_KB_CALC_DISPLAY``). The modules that pin the mechanism BEHIND the switch
— the judge, the block, the planner's verdict, the golden scorer's block rule — turn
it on with this one fixture; the default is pinned in ``test_kb_calc_display_off.py``.

Imported by name (the tests run with ``--noconftest`` too)::

    from ._kb_calc_display import calc_display_on  # noqa: F401
    pytestmark = pytest.mark.usefixtures("calc_display_on")
"""
from __future__ import annotations

import pytest


@pytest.fixture()
def calc_display_on(monkeypatch):
    monkeypatch.setenv("AGENTOS_KB_CALC_DISPLAY", "true")
