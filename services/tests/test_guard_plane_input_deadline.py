"""The optional deadline cap: sent with a check only when the setting is set, and never above it."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from services.api.config.guard_plane_settings import GuardPlaneSettings
from services.runtime.ai.guard import engine, guard_plane_input
from services.tests._guard_plane_input_support import CONN, HI_RU, gp_verdict, install


def set_settings(monkeypatch, **fields):
    from services.api import config

    monkeypatch.setattr(config, "settings", config.settings.model_copy(update=fields))


def check_sent_deadline(monkeypatch, timeout_s):
    monkeypatch.setattr(engine, "_guard_timeout_s", lambda: timeout_s)
    rec = install(monkeypatch, verdict=gp_verdict("allow", "fastpath", "none"), mode="enforce")
    guard_plane_input.check_input(
        HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1"
    )
    return rec.client.calls[0].get("deadline_ms")


@pytest.mark.parametrize("value", ["0", "-5", "1.5", "soon"])
def test_a_malformed_deadline_cap_stops_settings_from_loading(monkeypatch, value):
    monkeypatch.setenv("AGENTOS_GUARD_PLANE_MAX_DEADLINE_MS", value)
    with pytest.raises(ValidationError):
        GuardPlaneSettings()


@pytest.mark.parametrize("timeout_s", [3.0, 10.0])
def test_no_deadline_is_sent_while_the_cap_setting_is_unset(monkeypatch, timeout_s):
    assert check_sent_deadline(monkeypatch, timeout_s) is None


def test_deadline_follows_the_guard_timeout_under_the_cap(monkeypatch):
    set_settings(monkeypatch, guard_plane_max_deadline_ms=5000)
    assert check_sent_deadline(monkeypatch, 3.0) == 3000


def test_deadline_is_capped_at_the_setting(monkeypatch):
    set_settings(monkeypatch, guard_plane_max_deadline_ms=5000)
    assert check_sent_deadline(monkeypatch, 10.0) == 5000


def test_no_deadline_when_the_guard_timeout_is_unset(monkeypatch):
    set_settings(monkeypatch, guard_plane_max_deadline_ms=5000)
    assert check_sent_deadline(monkeypatch, None) is None


def test_output_check_in_enforce_carries_the_capped_deadline(monkeypatch):
    monkeypatch.setattr(engine, "_guard_timeout_s", lambda: 10.0)
    set_settings(monkeypatch, guard_plane_max_deadline_ms=5000, guard_plane_output_mode="enforce")
    rec = install(
        monkeypatch, verdict=gp_verdict("allow", "fastpath", "none", direction="output"), mode="off"
    )
    guard_plane_input.check_output(
        "Câu hỏi", "Câu trả lời", conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1"
    )
    assert rec.client.calls[0].get("deadline_ms") == 5000
