"""TD-0349 — ``LLMService.complete(timeout=…)`` is the WHOLE call's budget.

The guard passes ``timeout=guard_timeout_s``; ``complete`` then retried a transient
fault up to ``_MAX_RETRIES`` times, each with a fresh per-request timeout plus backoff,
so the wall clock could reach ~3× the guard's budget. Fake clock, no network.
"""
from __future__ import annotations

from contextlib import nullcontext

import httpx
import pytest

from services.runtime.ai import llm_service as mod


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def harness(monkeypatch):
    clock = _Clock()
    calls: list[float | None] = []
    monkeypatch.setattr(mod, "time", clock)
    monkeypatch.setattr(mod, "_resolve_tier_config", lambda *a, **k: (
        "guard", {"model": "m", "provider": mod._LLM_PROVIDER_OPENAI_COMPAT,
                  "base_url": "http://x.test/v1"}))
    monkeypatch.setattr(mod, "_check_breaker", lambda *_: None)
    monkeypatch.setattr(mod, "llm_slot", lambda *_: nullcontext())
    monkeypatch.setattr(mod, "_record_failure", lambda *_: None)
    monkeypatch.setattr(mod, "_bump_metric", lambda *a, **k: None)
    monkeypatch.setattr(mod.LLMService, "_audit", lambda self, **k: None)

    def _invoke(self, *, tier_cfg, **_):
        calls.append(tier_cfg.get("timeout"))
        clock.now += 0.6  # each attempt burns 0.6 s before a retryable 503
        req = httpx.Request("POST", "http://x.test/v1/chat/completions")
        raise httpx.HTTPStatusError("503", request=req, response=httpx.Response(503, request=req))

    monkeypatch.setattr(mod.LLMService, "_invoke_openai_compat", _invoke)
    svc = mod.LLMService.__new__(mod.LLMService)
    return svc, clock, calls


def _complete(svc, **kw):
    return svc.complete(feature="guard.input", system_prompt="s", user_prompt="u",
                        metadata={"dataset_kind": "synthetic"}, **kw)


def test_retries_stop_once_the_timeout_budget_is_spent(harness):
    svc, clock, calls = harness
    start = clock.now
    with pytest.raises(mod.LLMUnavailableError):
        _complete(svc, timeout=1.0)
    assert len(calls) == 1  # 0.6 s spent + ≥0.5 s backoff would exceed the 1.0 s budget
    assert clock.now - start <= 1.0


def test_a_retry_inherits_only_the_remaining_budget(harness):
    svc, clock, calls = harness
    start = clock.now
    with pytest.raises(mod.LLMUnavailableError):
        _complete(svc, timeout=3.0)
    assert len(calls) >= 2
    assert calls[0] == 3.0 and all(t < 3.0 for t in calls[1:])
    assert clock.now - start <= 3.0 + 0.6  # last attempt may use at most what was left


def test_no_timeout_keeps_full_retry_count(harness):
    svc, _clock, calls = harness
    with pytest.raises(mod.LLMUnavailableError):
        _complete(svc)
    assert len(calls) == mod._MAX_RETRIES
