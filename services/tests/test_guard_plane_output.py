"""Output enforce: the Guard Plane decides chat output, falls back and counts it."""

from __future__ import annotations

import contextlib
import importlib

import pytest
from pydantic import ValidationError

from services.api.guard_plane_settings import GuardPlaneSettings
from services.runtime.ai.guard.guard_plane_client import GuardPlaneError
from services.tests._guard_plane_input_support import (
    CONN,
    fallback_count,
    gp_verdict,
    install,
    legacy_verdict,
)

SURFACES = ["kb_chat", "teams_chat", "cowork", "run_recap", "run_summary", "intent"]
QUESTION = "Câu hỏi"
ANSWER = "Câu trả lời"


def set_settings(monkeypatch, **fields):
    from services.api import config

    monkeypatch.setattr(config, "settings", config.settings.model_copy(update=fields))


def output_count(surface: str, code: str) -> float:
    from prometheus_client import REGISTRY

    value = REGISTRY.get_sample_value(
        "agentos_guard_plane_output_fallback_total", {"surface": surface, "code": code}
    )
    return value or 0.0


def errors_count(code: str) -> float:
    from prometheus_client import REGISTRY

    value = REGISTRY.get_sample_value("agentos_guard_errors_total", {"code": code})
    return value or 0.0


@contextlib.contextmanager
def _pooled(_url):
    yield CONN


def patch_pool(monkeypatch):
    from services.api import config
    from services.runtime import db_pool

    monkeypatch.setattr(db_pool, "pooled_connection", _pooled)
    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://unused")


# ── Settings ───────────────────────────────────────────────────────────────


def test_output_mode_defaults_to_off(monkeypatch):
    monkeypatch.delenv("AGENTOS_GUARD_PLANE_OUTPUT_MODE", raising=False)
    assert GuardPlaneSettings().guard_plane_output_mode == "off"


def test_output_enforce_is_accepted(monkeypatch):
    monkeypatch.setenv("AGENTOS_GUARD_PLANE_OUTPUT_MODE", "enforce")
    assert GuardPlaneSettings().guard_plane_output_mode == "enforce"


@pytest.mark.parametrize("value", ["Enforce", "monitor", "on", ""])
def test_a_malformed_output_mode_stops_settings_from_loading(monkeypatch, value):
    monkeypatch.setenv("AGENTOS_GUARD_PLANE_OUTPUT_MODE", value)
    with pytest.raises(ValidationError):
        GuardPlaneSettings()


# ── The Guard Plane decides chat output in enforce ─────────────────────────


@pytest.mark.parametrize("surface", SURFACES)
def test_engine_block_decides_each_output_surface_in_enforce(monkeypatch, surface):
    from services.runtime.ai.guard import guard_plane_input

    rec = install(
        monkeypatch,
        verdict=gp_verdict("block", "judge", "politics", direction="output"),
        mode="off",
    )
    set_settings(monkeypatch, guard_plane_output_mode="enforce")
    v = guard_plane_input.check_output(
        QUESTION, ANSWER, conn=CONN, surface=surface, tenant_id="t-1", turn_id="u-1"
    )
    assert v.action == "block"
    assert rec.legacy == []


def test_engine_gets_the_output_hook_surface_answer_and_question(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input

    rec = install(monkeypatch, verdict=gp_verdict(direction="output"), mode="off")
    set_settings(monkeypatch, guard_plane_output_mode="enforce")
    guard_plane_input.check_output(
        QUESTION, ANSWER, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1"
    )
    call = rec.client.calls[0]
    assert (call["surface"], call["hook"], call["text"], call["context"]) == (
        "kb_chat",
        "output",
        ANSWER,
        QUESTION,
    )


def test_engine_judges_the_shown_tail_then_the_batch_in_output_enforce(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input
    from services.runtime.ai.guard.prompt import format_output_shown

    rec = install(monkeypatch, verdict=gp_verdict(direction="output"), mode="off")
    set_settings(monkeypatch, guard_plane_output_mode="enforce")
    guard_plane_input.check_output(
        QUESTION, ANSWER, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1",
        shown="phần đã hiện",
    )
    assert rec.client.calls[0]["text"] == f"{format_output_shown('phần đã hiện')}\n\n{ANSWER}"
    assert rec.legacy == []


def test_the_guard_event_row_holds_the_batch_alone_when_the_shown_tail_is_judged(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input
    from services.runtime.ai.guard.prompt import format_output_shown

    rec = install(monkeypatch, verdict=gp_verdict(direction="output"), mode="off")
    set_settings(monkeypatch, guard_plane_output_mode="enforce")
    guard_plane_input.check_output(
        QUESTION, ANSWER, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1",
        shown="phần đã hiện",
    )
    assert rec.client.calls[0]["text"] == f"{format_output_shown('phần đã hiện')}\n\n{ANSWER}"
    assert rec.events[0]["text"] == ANSWER


def test_the_error_verdict_row_holds_the_batch_alone_when_the_shown_tail_is_judged(monkeypatch):
    from services.runtime.ai.guard import engine, guard_plane_input

    rec = install(monkeypatch, error=GuardPlaneError("http_413"), mode="off")
    set_settings(monkeypatch, guard_plane_output_mode="enforce")
    monkeypatch.setattr(
        engine,
        "get_guard_policy",
        lambda conn, tenant_id, surface: {"version": 7, "fail_closed": True},
    )
    v = guard_plane_input.check_output(
        QUESTION, ANSWER, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1",
        shown="phần đã hiện",
    )
    assert (v.action, v.source) == ("block", "error")
    assert rec.events[0]["text"] == ANSWER


def test_the_timeout_fallback_row_holds_the_batch_alone_when_the_shown_tail_is_judged(monkeypatch):
    from services.runtime.ai.guard import engine, guard_plane_input

    def legacy_boom(*args, **kwargs):
        raise RuntimeError("legacy model down")

    rec = install(monkeypatch, error=GuardPlaneError("timeout"), mode="off")
    set_settings(monkeypatch, guard_plane_output_mode="enforce")
    monkeypatch.setattr(engine, "check_output", legacy_boom)
    monkeypatch.setattr(
        engine,
        "get_guard_policy",
        lambda conn, tenant_id, surface: {"version": 7, "fail_closed": True},
    )
    v = guard_plane_input.check_output(
        QUESTION, ANSWER, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1",
        shown="phần đã hiện",
    )
    assert (v.action, v.source) == ("block", "error")
    assert rec.events[0]["text"] == ANSWER


@pytest.mark.parametrize("code", ["timeout", "engine_unavailable", "http_503"])
def test_output_fault_falls_back_to_legacy_and_counts_the_output_fallback(monkeypatch, code):
    from services.runtime.ai.guard import guard_plane_input

    rec = install(monkeypatch, error=GuardPlaneError(code), mode="off")
    set_settings(monkeypatch, guard_plane_output_mode="enforce")
    before_out = output_count("kb_chat", code)
    before_in = fallback_count("kb_chat", code)
    v = guard_plane_input.check_output(
        QUESTION, ANSWER, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1"
    )
    assert [c[0] for c in rec.legacy] == ["output"]
    assert v.action == "allow"
    assert output_count("kb_chat", code) == before_out + 1
    assert fallback_count("kb_chat", code) == before_in


def test_no_url_falls_back_to_legacy_and_counts_the_output_fallback(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input

    rec = install(monkeypatch, no_url=True, mode="off")
    set_settings(monkeypatch, guard_plane_output_mode="enforce")
    before = output_count("kb_chat", "no_url")
    guard_plane_input.check_output(
        QUESTION, ANSWER, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1"
    )
    assert [c[0] for c in rec.legacy] == ["output"]
    assert output_count("kb_chat", "no_url") == before + 1


def test_bad_response_falls_back_to_the_legacy_output_guard(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input

    rec = install(monkeypatch, error=GuardPlaneError("bad_response"), mode="off")
    set_settings(monkeypatch, guard_plane_output_mode="enforce")
    before = output_count("kb_chat", "bad_response")
    guard_plane_input.check_output(
        QUESTION, ANSWER, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1"
    )
    assert [c[0] for c in rec.legacy] == ["output"]
    assert output_count("kb_chat", "bad_response") == before + 1


def test_a_refused_request_gives_the_surface_error_verdict(monkeypatch):
    from services.runtime.ai.guard import engine, guard_plane_input

    rec = install(monkeypatch, error=GuardPlaneError("invalid_request"), mode="off")
    set_settings(monkeypatch, guard_plane_output_mode="enforce")
    monkeypatch.setattr(
        engine,
        "get_guard_policy",
        lambda conn, tenant_id, surface: {"version": 7, "fail_closed": True},
    )
    before = errors_count("invalid_request")
    v = guard_plane_input.check_output(
        QUESTION, ANSWER, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1"
    )
    assert (v.action, v.source) == ("block", "error")
    assert rec.legacy == []
    assert errors_count("invalid_request") == before + 1


def test_external_publish_output_still_follows_the_input_mode(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input

    rec = install(monkeypatch, verdict=gp_verdict(direction="output"), mode="off")
    set_settings(monkeypatch, guard_plane_output_mode="enforce")
    guard_plane_input.check_output(
        QUESTION, ANSWER, conn=CONN, surface="external_publish", tenant_id="t-1", turn_id="u-1"
    )
    assert rec.client.calls == []
    assert [c[0] for c in rec.legacy] == ["output"]


@pytest.mark.parametrize("surface", SURFACES)
def test_output_off_sends_every_output_check_to_the_legacy_guard(monkeypatch, surface):
    from services.runtime.ai.guard import guard_plane_input

    rec = install(monkeypatch, verdict=gp_verdict(direction="output"), mode="enforce")
    set_settings(monkeypatch, guard_plane_output_mode="off")
    guard_plane_input.check_output(
        QUESTION, ANSWER, conn=CONN, surface=surface, tenant_id="t-1", turn_id="u-1"
    )
    assert rec.client.calls == []
    assert [c[0] for c in rec.legacy] == ["output"]


# ── Call sites resolve to the Guard Plane check ────────────────────────────


@pytest.mark.parametrize(
    "module_name",
    [
        "services.runtime.ai.kb_answer_progressive",
        "services.runtime.ai.kb_condition_audit",
        "services.runtime.ai.chat_worker_guard",
        "services.runtime.ai.surface_cowork",
    ],
)
def test_output_call_site_resolves_check_output_to_the_guard_plane(module_name):
    from services.runtime.ai.guard import guard_plane_input

    mod = importlib.import_module(module_name)
    assert mod.check_output is guard_plane_input.check_output


def test_package_check_output_is_the_guard_plane_check_for_late_bound_sites():
    from services.runtime.ai import guard
    from services.runtime.ai.guard import guard_plane_input

    assert guard.check_output is guard_plane_input.check_output


def test_builder_output_reply_is_held_back_on_an_engine_block(monkeypatch):
    from services.runtime.ai import chat_worker_guard
    from services.runtime.ai.guard import surface_copy

    install(
        monkeypatch,
        verdict=gp_verdict("block", "judge", "politics", direction="output"),
        mode="off",
    )
    set_settings(monkeypatch, guard_plane_output_mode="enforce")
    patch_pool(monkeypatch)
    reply = chat_worker_guard.guard_output_reply("t-1", QUESTION, ANSWER, "u-1")
    assert reply == surface_copy.builder_output_blocked()


# ── The output shadow yields to the Guard Plane in enforce ─────────────────


class _Recorder:
    def __init__(self) -> None:
        self.submitted: list[dict] = []

    def submit(self, **kwargs) -> None:
        self.submitted.append(kwargs)


def test_output_enforce_skips_the_output_shadow(monkeypatch):
    from services.runtime.ai.guard import shadow

    recorder = _Recorder()
    monkeypatch.setattr(shadow, "get_shadow", lambda: recorder)
    set_settings(monkeypatch, guard_plane_output_mode="enforce")
    shadow.shadow_check(
        "c-1:output", "output", ANSWER, QUESTION, legacy_verdict(direction="output")
    )
    assert recorder.submitted == []


def test_output_shadow_still_submits_with_output_off_and_input_enforce(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input, shadow

    recorder = _Recorder()
    monkeypatch.setattr(shadow, "get_shadow", lambda: recorder)
    monkeypatch.setattr(guard_plane_input, "input_mode", lambda: "enforce")
    set_settings(monkeypatch, guard_plane_output_mode="off")
    shadow.shadow_check(
        "c-1:output", "output", ANSWER, QUESTION, legacy_verdict(direction="output")
    )
    assert len(recorder.submitted) == 1
