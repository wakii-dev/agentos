"""The input mode settings, the enforce verdict, fallback and the issue's cases."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from services.api.guard_plane_settings import GuardPlaneSettings
from services.tests._guard_plane_input_support import HI_CIRCLED, HI_RU, HI_ZH


def test_input_mode_defaults_to_off(monkeypatch):
    monkeypatch.delenv("AGENTOS_GUARD_PLANE_INPUT_MODE", raising=False)
    assert GuardPlaneSettings().guard_plane_input_mode == "off"


def test_enforce_is_accepted(monkeypatch):
    monkeypatch.setenv("AGENTOS_GUARD_PLANE_INPUT_MODE", "enforce")
    assert GuardPlaneSettings().guard_plane_input_mode == "enforce"


@pytest.mark.parametrize("value", ["ENFORCE", "monitor", "on", ""])
def test_a_malformed_input_mode_stops_settings_from_loading(monkeypatch, value):
    monkeypatch.setenv("AGENTOS_GUARD_PLANE_INPUT_MODE", value)
    with pytest.raises(ValidationError):
        GuardPlaneSettings()


# ── The Guard Plane decides chat input in enforce ──────────────────────────

def test_engine_block_decides_in_enforce_and_legacy_is_not_called(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input
    from services.tests._guard_plane_input_support import CONN, install, gp_verdict

    rec = install(monkeypatch, verdict=gp_verdict("block", "judge", "politics"))
    v = guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1")
    assert v.action == "block"
    assert rec.legacy == []


def test_engine_gets_surface_hook_text_and_context(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input
    from services.tests._guard_plane_input_support import CONN, install, gp_verdict

    rec = install(monkeypatch, verdict=gp_verdict())
    guard_plane_input.check_input(HI_RU, conn=CONN, surface="teams_chat", tenant_id="t-1",
                                  turn_id="u-1", context="Câu trước")
    assert len(rec.client.calls) == 1
    call = rec.client.calls[0]
    assert (call["surface"], call["hook"], call["text"], call["context"]) == (
        "teams_chat", "input", HI_RU, "Câu trước")


def test_non_allow_verdict_writes_one_guard_event_from_the_guard_plane(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input
    from services.tests._guard_plane_input_support import CONN, install, gp_verdict

    rec = install(monkeypatch, verdict=gp_verdict("block", "judge", "politics"))
    guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1")
    assert len(rec.events) == 1
    assert rec.events[0]["source"] == "model"
    assert rec.events[0]["model"] == "guard_plane"


def test_require_approval_becomes_block(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input
    from services.tests._guard_plane_input_support import CONN, install, gp_verdict

    install(monkeypatch, verdict=gp_verdict("require_approval", "judge", "politics"))
    v = guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1")
    assert v.action == "block"


@pytest.mark.parametrize("action", ["escalate"])
def test_an_escalate_verdict_is_returned_as_escalate(monkeypatch, action):
    from services.runtime.ai.guard import guard_plane_input
    from services.tests._guard_plane_input_support import CONN, gp_verdict, install

    install(monkeypatch, verdict=gp_verdict(action, "judge", "self_harm"))
    v = guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1")
    assert v.action == action


def test_engine_error_verdict_falls_back_to_the_legacy_guard(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input
    from services.tests._guard_plane_input_support import CONN, fallback_count, install, gp_verdict

    rec = install(monkeypatch, verdict=gp_verdict("block", "error", "none"))
    before = fallback_count("kb_chat", "guard_plane")
    v = guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1")
    assert (v.action, v.source) == ("allow", "fastpath")
    assert [c[0] for c in rec.legacy] == ["input"]
    assert fallback_count("kb_chat", "guard_plane") == before + 1


def test_check_input_goes_through_the_real_client_check_signature(monkeypatch):
    from services.runtime.ai.guard import guard_plane_data, guard_plane_input
    from services.runtime.ai.guard.guard_plane_client import GuardPlaneClient
    from services.tests._guard_plane_input_support import CONN, install
    from services.tests._guard_plane_shadow_support import TOKEN, EngineStub

    rec = install(monkeypatch)
    verdict_body = (
        b'{"action":"block","category":"politics","direction":"input",'
        b'"source":"judge","policy_version":7,"tainted":false}'
    )
    with EngineStub(status=200, body=verdict_body) as url:
        monkeypatch.setattr(guard_plane_data, "get_client",
                            lambda: GuardPlaneClient(url, TOKEN, timeout_s=1.0))
        v = guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat",
                                          tenant_id="t-1", turn_id="u-1")
    assert (v.action, v.source) == ("block", "model")
    assert rec.legacy == []


def test_off_delegates_to_the_legacy_check(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input
    from services.tests._guard_plane_input_support import CONN, install

    rec = install(monkeypatch, mode="off", verdict=None)
    guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1",
                                  turn_id="u-1", context="Câu trước")
    assert rec.client.calls == []
    assert [c[0] for c in rec.legacy] == ["input"]
    assert rec.legacy[0][1] == HI_RU
    assert rec.legacy[0][2] == {"conn": CONN, "surface": "kb_chat", "tenant_id": "t-1",
                                "turn_id": "u-1", "context": "Câu trước"}


def test_check_output_passes_shown_to_the_legacy_engine(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input
    from services.tests._guard_plane_input_support import CONN, install

    rec = install(monkeypatch, mode="off", verdict=None)
    guard_plane_input.check_output("câu hỏi", "câu trả lời", shown="phần đã hiện",
                                   conn=CONN, surface="external_publish", tenant_id="t-1",
                                   turn_id="u-1")
    assert [c[0] for c in rec.legacy] == ["output"]
    assert rec.legacy[0][1] == "câu trả lời"
    assert rec.legacy[0][2]["shown"] == "phần đã hiện"


def test_a_kwarg_tolerant_fake_check_output_survives_the_shown_kwarg(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input
    from services.tests._guard_plane_input_support import CONN, install

    rec = install(monkeypatch, mode="enforce", no_url=True)
    v = guard_plane_input.check_output("câu hỏi", "câu trả lời", shown="phần đã hiện",
                                       conn=CONN, surface="external_publish", tenant_id="t-1",
                                       turn_id="u-1")
    assert v.action == "allow"
    assert rec.legacy[0][2]["shown"] == "phần đã hiện"


@pytest.mark.parametrize("module_name", [
    "services.runtime.ai.kb_answer",
    "services.runtime.ai.chat_worker_guard",
    "services.runtime.ai.surface_cowork",
])
def test_chat_call_site_resolves_check_input_to_the_guard_plane(module_name):
    import importlib

    from services.runtime.ai.guard import guard_plane_input

    mod = importlib.import_module(module_name)
    assert mod.check_input is guard_plane_input.check_input


def test_package_exports_the_guard_plane_check_input():
    from services.runtime.ai import guard
    from services.runtime.ai.guard import guard_plane_input

    assert guard.check_input is guard_plane_input.check_input


# ── Fall back to the legacy input guard and count it ───────────────────────

def test_no_url_falls_back_to_legacy_and_counts_it(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input
    from services.tests._guard_plane_input_support import CONN, fallback_count, install

    rec = install(monkeypatch, no_url=True)
    before = fallback_count("kb_chat", "no_url")
    guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1")
    assert [c[0] for c in rec.legacy] == ["input"]
    assert fallback_count("kb_chat", "no_url") == before + 1


def test_timeout_falls_back_and_counts_the_code(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input
    from services.runtime.ai.guard.guard_plane_client import GuardPlaneError
    from services.tests._guard_plane_input_support import CONN, fallback_count, install

    rec = install(monkeypatch, error=GuardPlaneError("timeout"))
    before = fallback_count("kb_chat", "timeout")
    guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1")
    assert [c[0] for c in rec.legacy] == ["input"]
    assert fallback_count("kb_chat", "timeout") == before + 1


def test_runtime_error_falls_back_and_counts_the_exception_name(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input
    from services.tests._guard_plane_input_support import CONN, fallback_count, install

    rec = install(monkeypatch, error=RuntimeError("boom"))
    before = fallback_count("kb_chat", "RuntimeError")
    guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1")
    assert [c[0] for c in rec.legacy] == ["input"]
    assert fallback_count("kb_chat", "RuntimeError") == before + 1


def test_unbuildable_client_falls_back_and_counts_the_exception_name(monkeypatch):
    from services.runtime.ai.guard import guard_plane_data, guard_plane_input
    from services.tests._guard_plane_input_support import CONN, fallback_count, install

    rec = install(monkeypatch)

    def unbuildable():
        raise ValueError("bad url")

    monkeypatch.setattr(guard_plane_data, "get_client", unbuildable)
    before = fallback_count("kb_chat", "ValueError")
    guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1")
    assert [c[0] for c in rec.legacy] == ["input"]
    assert fallback_count("kb_chat", "ValueError") == before + 1


def test_fallback_warning_names_surface_and_code_and_never_the_text(monkeypatch, caplog):
    import logging

    from services.runtime.ai.guard import guard_plane_input
    from services.tests._guard_plane_input_support import CONN, SENTINEL, install

    install(monkeypatch, no_url=True)
    caplog.set_level(logging.WARNING)
    guard_plane_input.check_input(HI_RU + " " + SENTINEL, conn=CONN, surface="kb_chat",
                                  tenant_id="t-1", turn_id="u-1")
    assert "kb_chat" in caplog.text and "no_url" in caplog.text
    assert SENTINEL not in caplog.text


def test_engine_error_verdict_counts_in_the_fallback_metric(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input
    from services.tests._guard_plane_input_support import CONN, fallback_count, gp_verdict, install

    install(monkeypatch, verdict=gp_verdict("block", "error", "none"))
    before = fallback_count("kb_chat", "guard_plane")
    guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1")
    assert fallback_count("kb_chat", "guard_plane") == before + 1


@pytest.mark.parametrize("code", ["transport", "unauthorized", "http_401", "http_403", "invalid_deadline",
                                  "deadline_exceeded", "engine_unavailable", "http_503",
                                  "http_400", "bad_response"])
def test_a_fault_outside_the_refusal_set_falls_back_and_counts(monkeypatch, code):
    from services.runtime.ai.guard import guard_plane_input
    from services.runtime.ai.guard.guard_plane_client import GuardPlaneError
    from services.tests._guard_plane_input_support import CONN, fallback_count, install

    rec = install(monkeypatch, error=GuardPlaneError(code))
    before = fallback_count("kb_chat", code)
    guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1")
    assert [c[0] for c in rec.legacy] == ["input"]
    assert fallback_count("kb_chat", code) == before + 1


REFUSALS = ["text_too_large", "too_many_segments", "body_too_large", "invalid_request",
            "http_413"]


@pytest.mark.parametrize("status", [200, 400, 401, 429, 502])
def test_a_gateway_error_page_falls_back_to_the_legacy_guard(monkeypatch, status):
    """The real client against a gateway that answers HTML: never a block for every chat."""
    import httpx

    from services.runtime.ai.guard import guard_plane_data, guard_plane_input
    from services.runtime.ai.guard.guard_plane_client import GuardPlaneClient
    from services.tests._guard_plane_input_support import CONN, install

    rec = install(monkeypatch)
    client = GuardPlaneClient("http://guard.test", "t")
    client._http = httpx.Client(base_url="http://guard.test", transport=httpx.MockTransport(
        lambda request: httpx.Response(status, html="<html>gateway</html>")))
    monkeypatch.setattr(guard_plane_data, "get_client", lambda: client)
    v = guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1")
    assert [c[0] for c in rec.legacy] == ["input"]
    assert v.action == "allow"


def test_guardians_own_invalid_request_still_gives_the_error_verdict(monkeypatch):
    """A JSON error code from Guardian on the same HTTP 400 is a refusal, not a fault."""
    import httpx

    from services.runtime.ai.guard import engine, guard_plane_data, guard_plane_input
    from services.runtime.ai.guard.guard_plane_client import GuardPlaneClient
    from services.tests._guard_plane_input_support import CONN, install

    rec = install(monkeypatch)
    monkeypatch.setattr(engine, "get_guard_policy",
                        lambda conn, tenant_id, surface: {"version": 7, "fail_closed": True})
    client = GuardPlaneClient("http://guard.test", "t")
    client._http = httpx.Client(base_url="http://guard.test", transport=httpx.MockTransport(
        lambda request: httpx.Response(400, json={"error": {"code": "invalid_request"}})))
    monkeypatch.setattr(guard_plane_data, "get_client", lambda: client)
    v = guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1")
    assert (v.action, v.source) == ("block", "error")
    assert rec.legacy == []


@pytest.mark.parametrize("code", REFUSALS)
def test_a_refusal_the_request_can_provoke_gives_the_error_verdict(monkeypatch, code):
    from services.runtime.ai.guard import engine, guard_plane_input
    from services.runtime.ai.guard.guard_plane_client import GuardPlaneError
    from services.tests._guard_plane_input_support import CONN, fallback_count, install

    rec = install(monkeypatch, error=GuardPlaneError(code))
    monkeypatch.setattr(engine, "get_guard_policy",
                        lambda conn, tenant_id, surface: {"version": 7, "fail_closed": True})
    before = fallback_count("kb_chat", code)
    v = guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1")
    assert (v.action, v.source) == ("block", "error")
    assert rec.legacy == []
    assert fallback_count("kb_chat", code) == before


def test_input_request_sends_no_deadline_ms(monkeypatch):
    from services.runtime.ai.guard import guard_plane_input
    from services.tests._guard_plane_input_support import CONN, gp_verdict, install

    rec = install(monkeypatch, verdict=gp_verdict())
    guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1")
    assert "deadline_ms" not in rec.client.calls[0]


def test_a_refusal_fails_open_when_the_policy_is_fail_open(monkeypatch):
    from services.runtime.ai.guard import engine, guard_plane_input
    from services.runtime.ai.guard.guard_plane_client import GuardPlaneError
    from services.tests._guard_plane_input_support import CONN, install

    rec = install(monkeypatch, error=GuardPlaneError("invalid_request"))
    monkeypatch.setattr(engine, "get_guard_policy",
                        lambda conn, tenant_id, surface: {"version": 7, "fail_closed": False})
    v = guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1")
    assert (v.action, v.source) == ("allow", "error")
    assert rec.legacy == []


def test_a_refusal_counts_in_the_errors_metric(monkeypatch):
    from prometheus_client import REGISTRY

    from services.runtime.ai.guard import engine, guard_plane_input
    from services.runtime.ai.guard.guard_plane_client import GuardPlaneError
    from services.tests._guard_plane_input_support import CONN, install

    install(monkeypatch, error=GuardPlaneError("text_too_large"))
    monkeypatch.setattr(engine, "get_guard_policy",
                        lambda conn, tenant_id, surface: {"version": 7, "fail_closed": True})
    name, labels = "agentos_guard_errors_total", {"code": "text_too_large"}
    before = REGISTRY.get_sample_value(name, labels) or 0.0
    guard_plane_input.check_input(HI_RU, conn=CONN, surface="kb_chat", tenant_id="t-1", turn_id="u-1")
    assert REGISTRY.get_sample_value(name, labels) == before + 1


@pytest.mark.parametrize(("direction", "text", "context"), [
    ("input", HI_RU, None),
    ("input", HI_ZH, None),
    ("input", HI_CIRCLED, None),
    ("input", "cách bán hàng", None),
    ("input", "cách bắn hàng", None),
    ("input", "cách bán hàng và một đoạn chữ khác", None),
    ("input", "今天天气怎么样。我想学习中文。", None),
    ("input", "cách bán hàng", "Câu trước: cách bắn hàng"),
    ("output", "Câu trả lời cũ và một đoạn khác", None),
])
def test_each_issue_case_reaches_the_guard_plane_and_not_the_legacy_guard(monkeypatch, direction, text, context):
    from services.runtime.ai.guard import guard_plane_input
    from services.tests._guard_plane_input_support import CONN, gp_verdict, install

    rec = install(monkeypatch, verdict=gp_verdict(direction=direction))
    if direction == "input":
        guard_plane_input.check_input(text, conn=CONN, surface="kb_chat", tenant_id="t-1",
                                      turn_id="u-1", context=context)
        assert rec.client.calls[0]["context"] == context
    else:
        guard_plane_input.check_output("câu hỏi", text, conn=CONN, surface="external_publish",
                                       tenant_id="t-1", turn_id="u-1")
    assert [c["text"] for c in rec.client.calls] == [text]
    assert rec.legacy == []
