"""Catalog mode: the setting's values, and that off makes no engine call and runs no SQL."""
from __future__ import annotations

import pydantic
import pytest

from services.api.config import settings
from services.api.guard_plane_settings import GuardPlaneSettings
from services.runtime.ai.guard import guard_plane_data


class _RecordingCursor:
    def __init__(self) -> None:
        self.executed: list[str] = []

    def execute(self, sql, params=None):
        self.executed.append(sql)


def test_catalog_mode_defaults_to_off(monkeypatch):
    monkeypatch.delenv("AGENTOS_GUARD_PLANE_CATALOG_MODE", raising=False)
    assert GuardPlaneSettings().guard_plane_catalog_mode == "off"


@pytest.mark.parametrize("value", ["monitor", "enforce"])
def test_catalog_mode_accepts_its_values(monkeypatch, value):
    monkeypatch.setenv("AGENTOS_GUARD_PLANE_CATALOG_MODE", value)
    assert GuardPlaneSettings().guard_plane_catalog_mode == value


@pytest.mark.parametrize(("mode", "on_loop"), [("off", True), ("monitor", False),
                                               ("enforce", False)])
def test_a_refresh_that_calls_the_engine_leaves_the_event_loop(monkeypatch, mode, on_loop):
    import asyncio
    import threading

    from services.runtime.ai.guard import guard_plane_catalog

    monkeypatch.setattr(settings, "guard_plane_catalog_mode", mode)

    async def run():
        return await guard_plane_catalog.off_loop(threading.get_ident) == threading.get_ident()

    assert asyncio.run(run()) is on_loop


@pytest.mark.parametrize("value", ["Enforce", "shadow", "on", ""])
def test_malformed_catalog_mode_stops_settings_from_loading(monkeypatch, value):
    monkeypatch.setenv("AGENTOS_GUARD_PLANE_CATALOG_MODE", value)
    with pytest.raises(pydantic.ValidationError):
        GuardPlaneSettings()


def test_off_makes_no_engine_call_and_runs_no_sql(monkeypatch):
    monkeypatch.setattr(settings, "guard_plane_catalog_mode", "off")
    monkeypatch.setattr(settings, "guard_plane_url", "http://guard.test")
    monkeypatch.setattr(
        guard_plane_data, "get_client", lambda: pytest.fail("engine called in off mode")
    )
    from services.runtime.ai.guard import guard_plane_catalog

    cursor = _RecordingCursor()
    guard_plane_catalog.quarantine(
        cursor, "fptshop", [{"server_key": "inside", "tool_name": "t"}], {}
    )
    assert cursor.executed == []
