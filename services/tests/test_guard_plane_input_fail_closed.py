"""Enforce: a fault in the legacy fallback never reaches the caller."""

from __future__ import annotations

import contextlib
import logging

import pytest

from services.runtime.ai.guard import engine, guard_plane_data, guard_plane_input
from services.runtime.ai.guard.guard_plane_client import GuardPlaneError
from services.tests._guard_plane_input_support import (
    CONN,
    HI_RU,
    FakeGuardPlane,
    gp_verdict,
    install,
)


def boom(*args, **kwargs):
    raise RuntimeError("legacy model down")


def type_boom(*args, **kwargs):
    raise TypeError("legacy signature changed")


def policy(fail_closed: bool):
    return lambda conn, tenant_id, surface: {"version": 7, "fail_closed": fail_closed}


def errors_count(code: str) -> float:
    from prometheus_client import REGISTRY

    value = REGISTRY.get_sample_value("agentos_guard_errors_total", {"code": code})
    return value or 0.0


def set_output_enforce(monkeypatch):
    from services.api import config

    monkeypatch.setattr(
        config,
        "settings",
        config.settings.model_copy(update={"guard_plane_output_mode": "enforce"}),
    )


@contextlib.contextmanager
def _pooled(_url):
    yield CONN


def patch_pool(monkeypatch):
    from services.api import config
    from services.runtime import db_pool

    monkeypatch.setattr(db_pool, "pooled_connection", _pooled)
    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://unused")


def check(text: str = HI_RU):
    return guard_plane_input.check_input(
        text, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1"
    )


# ── Input enforce: the legacy fallback fails closed ────────────────────────


def test_input_fallback_that_raises_returns_a_block_and_raises_nothing(monkeypatch):
    install(monkeypatch, error=GuardPlaneError("timeout"), mode="enforce")
    monkeypatch.setattr(engine, "check_input", boom)
    monkeypatch.setattr(engine, "get_guard_policy", policy(True))
    v = check()
    assert (v.action, v.source) == ("block", "error")


@pytest.mark.parametrize("no_url", [False, True], ids=["url", "no_url"])
@pytest.mark.parametrize(("fail_closed", "action"), [(True, "block"), (False, "allow")])
def test_input_fallback_that_raises_follows_the_policy_fail_closed_flag(
    monkeypatch, no_url, fail_closed, action
):
    install(monkeypatch, error=GuardPlaneError("timeout"), mode="enforce", no_url=no_url)
    monkeypatch.setattr(engine, "check_input", boom)
    monkeypatch.setattr(engine, "get_guard_policy", policy(fail_closed))
    v = check()
    assert (v.action, v.source) == (action, "error")


def test_the_legacy_fallback_fault_is_counted_once_and_logged_without_the_text(monkeypatch, caplog):
    install(monkeypatch, error=GuardPlaneError("timeout"), mode="enforce")
    monkeypatch.setattr(engine, "check_input", boom)
    monkeypatch.setattr(engine, "get_guard_policy", policy(True))
    before = errors_count("legacy_fallback_error")
    with caplog.at_level(logging.WARNING):
        check()
    assert errors_count("legacy_fallback_error") == before + 1
    assert "kb_chat" in caplog.text and "legacy_fallback_error" in caplog.text
    assert HI_RU not in caplog.text


def test_the_legacy_fallback_log_names_the_exception_class(monkeypatch, caplog):
    install(monkeypatch, error=GuardPlaneError("timeout"), mode="enforce")
    monkeypatch.setattr(engine, "check_input", type_boom)
    monkeypatch.setattr(engine, "get_guard_policy", policy(True))
    with caplog.at_level(logging.WARNING):
        check()
    assert "TypeError" in caplog.text


def test_an_engine_verdict_survives_a_failed_guard_event_write(monkeypatch):
    class BrokenConn:
        def transaction(self):
            raise RuntimeError("db down")

    monkeypatch.setattr(guard_plane_input, "input_mode", lambda: "enforce")
    monkeypatch.setattr(
        guard_plane_data,
        "get_client",
        lambda: FakeGuardPlane(gp_verdict("block", "judge", "politics")),
    )
    v = guard_plane_input.check_input(
        HI_RU, conn=BrokenConn(), surface="kb_chat", tenant_id="t-1", turn_id="u-1"
    )
    assert (v.action, v.category) == ("block", "politics")


# ── Output enforce: the legacy fallback fails closed ───────────────────────


def test_output_fallback_that_raises_returns_a_block(monkeypatch):
    install(monkeypatch, error=GuardPlaneError("timeout"), mode="off")
    set_output_enforce(monkeypatch)
    monkeypatch.setattr(engine, "check_output", boom)
    monkeypatch.setattr(engine, "get_guard_policy", policy(True))
    v = guard_plane_input.check_output(
        "Câu hỏi", "Câu trả lời", conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1"
    )
    assert (v.action, v.source) == ("block", "error")


# ── Call sites: the builder chat keeps its busy line, or its held-back line ─


def test_builder_input_frame_returns_the_busy_frame_when_the_fallback_raises(monkeypatch):
    from services.runtime.ai.chat_worker_guard import guard_input_frame
    from services.runtime.ai.guard import surface_copy

    install(monkeypatch, error=GuardPlaneError("timeout"), mode="enforce")
    monkeypatch.setattr(engine, "check_input", boom)
    monkeypatch.setattr(engine, "get_guard_policy", policy(True))
    patch_pool(monkeypatch)
    frame = guard_input_frame("t-1", HI_RU, "u-1")
    assert frame is not None
    assert frame["data"]["reply"] == surface_copy.builder_busy()


def test_builder_output_reply_is_held_back_when_the_fallback_raises(monkeypatch):
    from services.runtime.ai.chat_worker_guard import guard_output_reply
    from services.runtime.ai.guard import surface_copy

    install(monkeypatch, error=GuardPlaneError("timeout"), mode="off")
    set_output_enforce(monkeypatch)
    monkeypatch.setattr(engine, "check_output", boom)
    monkeypatch.setattr(engine, "get_guard_policy", policy(True))
    patch_pool(monkeypatch)
    assert guard_output_reply("t-1", "Câu hỏi", "Câu trả lời", "u-1") == (
        surface_copy.builder_output_blocked()
    )


def test_builder_input_frame_still_fails_open_with_both_modes_off(monkeypatch):
    from services.runtime.ai.chat_worker_guard import guard_input_frame

    install(monkeypatch, mode="off")
    monkeypatch.setattr(engine, "check_input", boom)
    patch_pool(monkeypatch)
    assert guard_input_frame("t-1", HI_RU, "u-1") is None
