"""S3 decision tier: 1-token symbols, calibration, and the degrade policy.

Drives the REAL request/parse path over ``httpx.MockTransport`` (the seam the
existing ``test_llm_decision.py`` uses), so what is under test is the wire
contract — including the thing B-P0-3 is about: the readout must vote on
single-token SYMBOLS, never on labels that share a prefix.
"""
from __future__ import annotations

import json
import math

import httpx
import pytest

from services.runtime.ai import llm_decision
from services.runtime.intent import decision as t1

BASE_URL = "http://decision.test/v1"
MODEL = "decision-12b-test"


@pytest.fixture(autouse=True)
def _clean_probe_cache():
    llm_decision.reset_probe_cache()
    yield
    llm_decision.reset_probe_cache()


@pytest.fixture
def decision_env(monkeypatch):
    monkeypatch.setenv("LLM_DECISION_ENABLED", "1")
    monkeypatch.setenv("LLM_PROVIDER_DECISION", "openai_compat")
    monkeypatch.setenv("LLM_BASE_URL_DECISION", BASE_URL)
    monkeypatch.setenv("LLM_MODEL_DECISION", MODEL)
    monkeypatch.delenv("LLM_DECISION_TOP_LOGPROBS", raising=False)


def _logprobs(weights: dict[str, float]) -> list[dict]:
    """Top-k entries, each one byte like the real endpoint returns for ``A``."""
    return [{"token": token, "logprob": math.log(p),
             "bytes": [ord(token[0])]} for token, p in weights.items()]


def _transport(weights: dict[str, float], *, calls: list | None = None):
    def handle(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(json.loads(request.content))
        return httpx.Response(200, json={
            "choices": [{"message": {"content": next(iter(weights))},
                         "logprobs": {"content": [{
                             "token": next(iter(weights)),
                             "logprob": math.log(next(iter(weights.values()))),
                             "bytes": [ord(next(iter(weights))[0])],
                             "top_logprobs": _logprobs(weights)}]}}],
            "usage": {"prompt_tokens": 70, "completion_tokens": 1},
        })
    return httpx.MockTransport(handle)


# ── symbols, not labels (B-P0-3) ─────────────────────────────────────────────

def test_candidates_are_presented_as_single_character_symbols():
    options = t1.letter_options(["workflow:wf_a", "workflow:wf_b", "kb:hr"])
    assert list(options) == ["A", "B", "C"]
    assert all(len(symbol) == 1 and symbol.isascii() for symbol in options)


def test_two_labels_sharing_a_prefix_get_DIFFERENT_symbols(decision_env):
    """The exact collapse B-P0-3 describes: both labels start with the token
    ``workflow``, so a raw-label readout would split the vote. RED if the
    implementation ever passes labels to ``llm_decision.choose``."""
    calls: list = []
    options = t1.letter_options(["workflow:wf_mbb", "workflow:wf_vnpay"])
    choice = t1.choose_label(
        text_redacted="đối soát mbbank", options=options, temperature=1.0,
        transport=_transport({"A": 0.9, "B": 0.1}, calls=calls))
    assert choice is not None
    assert choice.label == "workflow:wf_mbb"
    assert choice.probs["workflow:wf_mbb"] > choice.probs["workflow:wf_vnpay"]
    # the wire request must not contain a raw label in the label set
    assert "workflow:wf_mbb" not in json.dumps(calls[0]["messages"][0])


def test_the_symbol_to_label_map_is_held_by_the_code(decision_env):
    options = t1.letter_options(["kb:hr", "workflow:wf_a"])
    choice = t1.choose_label(text_redacted="x", options=options,
                             temperature=1.0,
                             transport=_transport({"A": 0.8, "B": 0.2}))
    assert choice.symbol_map == {"A": "kb:hr", "B": "workflow:wf_a"}


def test_the_prompt_shows_human_titles_not_labels(decision_env):
    options = t1.letter_options(["workflow:wf_mbb", "kb:hr"])
    state = t1.build_state("đối soát", options,
                           {"workflow:wf_mbb": "Đối soát MBBank",
                            "kb:hr": "Hỏi quy định nhân sự"})
    assert "Đối soát MBBank" in state
    assert "workflow:wf_mbb" not in state
    assert state.rstrip().endswith("Trả lời:")


def test_a_single_candidate_is_not_a_choice():
    with pytest.raises(ValueError):
        t1.letter_options(["kb:hr"])


# ── calibration ──────────────────────────────────────────────────────────────

def test_temperature_one_is_the_identity():
    assert t1.calibrate({"a": 0.8, "b": 0.2}, 1.0) == {"a": 0.8, "b": 0.2}


def test_a_higher_temperature_flattens_the_readout():
    flat = t1.calibrate({"a": 0.9, "b": 0.1}, 3.0)
    assert flat["a"] < 0.9
    assert abs(sum(flat.values()) - 1.0) < 1e-9


def test_a_lower_temperature_sharpens_the_readout():
    sharp = t1.calibrate({"a": 0.6, "b": 0.4}, 0.5)
    assert sharp["a"] > 0.6


def test_calibration_is_robust_to_zero_and_bad_temperature():
    assert t1.calibrate({}, 1.0) == {}
    assert t1.calibrate({"a": 0.0}, 1.0) == {}
    assert t1.calibrate({"a": 0.7, "b": 0.3}, 0.0) == {"a": 0.7, "b": 0.3}


# ── failure policy (SDD 3.5 invariant 4) ─────────────────────────────────────

def test_a_disabled_tier_returns_none_so_the_caller_can_ask(monkeypatch):
    monkeypatch.delenv("LLM_DECISION_ENABLED", raising=False)
    options = t1.letter_options(["kb:hr", "workflow:wf_a"])
    assert t1.choose_label(text_redacted="x", options=options,
                           temperature=1.0) is None


def test_an_unreachable_endpoint_returns_none(decision_env):
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    options = t1.letter_options(["kb:hr", "workflow:wf_a"])
    assert t1.choose_label(text_redacted="x", options=options, temperature=1.0,
                           transport=httpx.MockTransport(boom)) is None


def test_an_endpoint_without_logprobs_raises(decision_env):
    """Fail-loud, never degraded past (ADR-0049): a gating decision read off a
    model that cannot report its confidence is a misconfiguration."""
    def no_logprobs(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "A"}, "logprobs": None}]})

    options = t1.letter_options(["kb:hr", "workflow:wf_a"])
    with pytest.raises(llm_decision.LogprobsUnsupportedError):
        t1.choose_label(text_redacted="x", options=options, temperature=1.0,
                        transport=httpx.MockTransport(no_logprobs))


def test_a_provider_that_cannot_do_logprobs_raises(monkeypatch, decision_env):
    monkeypatch.setenv("LLM_PROVIDER_DECISION", "anthropic")
    options = t1.letter_options(["kb:hr", "workflow:wf_a"])
    with pytest.raises(llm_decision.LogprobsUnsupportedError):
        t1.choose_label(text_redacted="x", options=options, temperature=1.0)


def test_the_tier_is_called_exactly_once_per_turn(decision_env):
    """SDD 3.10 test (b): one escalation must cost one call, not a retry loop."""
    calls: list = []
    options = t1.letter_options(["kb:hr", "workflow:wf_a"])
    t1.choose_label(text_redacted="x", options=options, temperature=1.0,
                    transport=_transport({"A": 0.7, "B": 0.3}, calls=calls))
    assert len(calls) == 1


def test_the_request_asks_for_one_token_at_temperature_zero(decision_env):
    calls: list = []
    options = t1.letter_options(["kb:hr", "workflow:wf_a"])
    t1.choose_label(text_redacted="x", options=options, temperature=1.0,
                    transport=_transport({"A": 0.7, "B": 0.3}, calls=calls))
    body = calls[0]
    assert body["max_tokens"] == 1
    assert body["temperature"] == 0
    assert body["logprobs"] is True


# ── the Noul (mood) question ─────────────────────────────────────────────────

def test_wants_action_returns_a_probability(decision_env):
    probability = t1.wants_action(
        text_redacted="log giúp em đơn nghỉ phép", candidate_title="Xin nghỉ phép",
        transport=_transport({"YES": 0.92, "NO": 0.08}))
    assert probability is not None
    assert probability > 0.5


def test_wants_action_returns_none_when_the_tier_is_down(monkeypatch):
    monkeypatch.delenv("LLM_DECISION_ENABLED", raising=False)
    assert t1.wants_action(text_redacted="x", candidate_title="y") is None


# ── the echo probe that replaces /tokenize (IR-5) ────────────────────────────

def test_the_symbol_probe_reports_unavailable_instead_of_raising(monkeypatch):
    monkeypatch.delenv("LLM_DECISION_ENABLED", raising=False)
    assert t1.probe_symbols() == {"ok": False, "reason": "tier_unavailable"}


def test_the_symbol_probe_confirms_the_alphabet(decision_env):
    result = t1.probe_symbols(transport=_transport({"A": 0.95, "B": 0.03,
                                                    "C": 0.02}))
    assert result["ok"] is True
    assert result["symbols"] == ["A", "B", "C"]


def test_every_symbol_is_one_ascii_byte():
    """The property the echo probe verifies on the served model, asserted here
    for the alphabet itself: one byte ⇒ one token on a byte-level BPE."""
    assert all(len(symbol.encode("utf-8")) == 1 for symbol in t1.SYMBOLS)
