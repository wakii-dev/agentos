"""Decision tier client — logprobs parsing + fail-loud (spec R-16, ADR-0049).

No network and no paid API: every case drives the REAL request-build / POST /
parse path over an ``httpx.MockTransport``, so what is under test is the wire
contract this module claims to implement (see its docstring for the
Context7-verified vLLM + ollama shapes), not a stub of it.

The two cases R-16 names explicitly:

* an endpoint that RETURNS logprobs ⇒ a normalised probability per label;
* an endpoint that returns none, with the tier ENABLED ⇒
  :class:`LogprobsUnsupportedError`, never a guessed number.

    bash tmp/pgtest.sh services/tests/test_llm_decision.py -q -p no:cacheprovider
"""
from __future__ import annotations

import json
import math

import httpx
import pytest
from prometheus_client import REGISTRY

from services.runtime.ai import llm_decision

BASE_URL = "http://decision.test/v1"
MODEL = "decision-12b-test"


# ── fixtures ─────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _clean_probe_cache():
    llm_decision.reset_probe_cache()
    yield
    llm_decision.reset_probe_cache()


@pytest.fixture
def decision_env(monkeypatch):
    """Tier ENABLED and pointed at the fake openai_compat endpoint."""
    monkeypatch.setenv("LLM_DECISION_ENABLED", "1")
    monkeypatch.setenv("LLM_PROVIDER_DECISION", "openai_compat")
    monkeypatch.setenv("LLM_BASE_URL_DECISION", BASE_URL)
    monkeypatch.setenv("LLM_MODEL_DECISION", MODEL)
    monkeypatch.delenv("LLM_DECISION_TOP_LOGPROBS", raising=False)
    return None


def _body(top: list[dict] | None, *, content: str = "YES",
          nest: str = "content") -> dict:
    """An OpenAI/vLLM chat-completion body, optionally carrying logprobs.

    ``nest='content'`` is the shape vLLM emits (per-token entries each with their
    own ``top_logprobs``); ``nest='flat'`` is the flat variant the parser also
    accepts; ``top=None`` means the endpoint answered WITHOUT logprobs (an older
    ollama build).
    """
    choice: dict = {"index": 0, "finish_reason": "length",
                    "message": {"role": "assistant", "content": content}}
    if top is not None:
        if nest == "flat":
            choice["logprobs"] = {"top_logprobs": top}
        elif nest == "chosen_only":
            choice["logprobs"] = {"content": [dict(top[0])]}
        else:
            choice["logprobs"] = {"content": [{
                "token": content, "logprob": top[0]["logprob"],
                "bytes": list(content.encode()), "top_logprobs": top}]}
    return {"id": "chatcmpl-test", "object": "chat.completion", "model": MODEL,
            "choices": [choice],
            "usage": {"prompt_tokens": 120, "completion_tokens": 1,
                      "total_tokens": 121}}


def _transport(body: dict, *, status: int = 200, capture: list | None = None):
    def handle(request: httpx.Request) -> httpx.Response:
        if capture is not None:
            capture.append(json.loads(request.content.decode()))
        return httpx.Response(status, json=body)

    return httpx.MockTransport(handle)


def _metric(name: str, labels: dict[str, str]) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


# ── request shape ────────────────────────────────────────────────────────────


def test_request_asks_for_logprobs_one_token_and_greedy_decoding(decision_env):
    """The payload is the closed-choice contract: logprobs on, max_tokens 1, T=0."""
    sent: list[dict] = []
    top = [{"token": "YES", "logprob": -0.1}, {"token": "NO", "logprob": -2.3}]
    llm_decision.choose(
        feature="unit", labels=("YES", "NO"), system_prompt="rules",
        user_prompt="question", transport=_transport(_body(top), capture=sent))
    assert len(sent) == 1
    payload = sent[0]
    assert payload["logprobs"] is True
    assert payload["top_logprobs"] == 5  # config default
    assert payload["max_tokens"] == llm_decision.MAX_TOKENS == 1
    assert payload["temperature"] == 0.0
    assert payload["stream"] is False
    assert payload["model"] == MODEL
    assert [m["role"] for m in payload["messages"]] == ["system", "user"]


def test_top_logprobs_is_configurable_and_clamped(monkeypatch, decision_env):
    """``LLM_DECISION_TOP_LOGPROBS`` is honoured; out-of-range falls back (ollama
    rejects > 20, so the config layer refuses to send one)."""
    sent: list[dict] = []
    top = [{"token": "YES", "logprob": -0.1}]
    monkeypatch.setenv("LLM_DECISION_TOP_LOGPROBS", "8")
    llm_decision.choose(feature="unit", labels=("YES", "NO"), system_prompt="s",
                        user_prompt="u", transport=_transport(_body(top), capture=sent))
    assert sent[-1]["top_logprobs"] == 8

    monkeypatch.setenv("LLM_DECISION_TOP_LOGPROBS", "999")
    llm_decision.choose(feature="unit", labels=("YES", "NO"), system_prompt="s",
                        user_prompt="u", transport=_transport(_body(top), capture=sent))
    assert sent[-1]["top_logprobs"] == 5

    monkeypatch.setenv("LLM_DECISION_TOP_LOGPROBS", "not-a-number")
    llm_decision.choose(feature="unit", labels=("YES", "NO"), system_prompt="s",
                        user_prompt="u", transport=_transport(_body(top), capture=sent))
    assert sent[-1]["top_logprobs"] == 5


def test_bearer_header_only_when_an_api_key_is_configured(monkeypatch, decision_env):
    seen: dict[str, str] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        seen.update(dict(request.headers))
        return httpx.Response(200, json=_body([{"token": "YES", "logprob": -0.1}]))

    llm_decision.choose(feature="unit", labels=("YES", "NO"), system_prompt="s",
                        user_prompt="u", transport=httpx.MockTransport(handle))
    assert "authorization" not in {k.lower() for k in seen}

    monkeypatch.setenv("LLM_API_KEY_DECISION", "tok-abc")
    llm_decision.choose(feature="unit", labels=("YES", "NO"), system_prompt="s",
                        user_prompt="u", transport=httpx.MockTransport(handle))
    assert seen["authorization"] == "Bearer tok-abc"


# ── probability from logprobs ────────────────────────────────────────────────


def test_probabilities_are_normalised_over_the_label_set(decision_env):
    top = [{"token": "YES", "logprob": -0.1}, {"token": "NO", "logprob": -2.3}]
    result = llm_decision.choose(
        feature="unit", labels=("YES", "NO"), system_prompt="s",
        user_prompt="u", transport=_transport(_body(top)))
    mass = math.exp(-0.1) + math.exp(-2.3)
    assert result.label == "YES"
    assert result.p("YES") == pytest.approx(math.exp(-0.1) / mass, abs=1e-6)
    assert result.p("NO") == pytest.approx(math.exp(-2.3) / mass, abs=1e-6)
    assert sum(result.probs.values()) == pytest.approx(1.0)
    assert result.raw_mass == pytest.approx(mass, abs=1e-6)
    assert result.model == MODEL


def test_judge_yes_no_returns_p_yes(decision_env):
    top = [{"token": "NO", "logprob": -0.05}, {"token": "YES", "logprob": -3.0}]
    p_yes = llm_decision.judge_yes_no(
        feature="unit", system_prompt="s", user_prompt="u",
        transport=_transport(_body(top, content="NO")))
    assert 0.0 < p_yes < 0.1


@pytest.mark.parametrize("token,expected_label", [
    ("Y", "YES"), (" YES", "YES"), ("yes", "YES"), ("N", "NO"), ("no", "NO"),
])
def test_tokenizer_variants_vote_for_the_right_label(token, expected_label):
    """Tokenizers disagree about leading spaces and word splits; a prefix of the
    label still has to count, or the gate would mis-read its own model."""
    probs, mass = llm_decision.label_probabilities(
        [{"token": token, "logprob": -0.01}], ("YES", "NO"))
    assert list(probs) == [expected_label]
    assert mass == pytest.approx(math.exp(-0.01), abs=1e-6)


def test_best_matching_entry_wins_per_label_no_double_counting():
    probs, _mass = llm_decision.label_probabilities(
        [{"token": "Y", "logprob": math.log(0.3)},
         {"token": "YES", "logprob": math.log(0.5)},
         {"token": "NO", "logprob": math.log(0.2)}],
        ("YES", "NO"))
    assert probs["YES"] == pytest.approx(0.5 / 0.7, abs=1e-6)


def test_flat_and_chosen_token_logprob_shapes_are_both_accepted(decision_env):
    top = [{"token": "YES", "logprob": -0.2}, {"token": "NO", "logprob": -1.9}]
    flat = llm_decision.choose(
        feature="unit", labels=("YES", "NO"), system_prompt="s", user_prompt="u",
        transport=_transport(_body(top, nest="flat")))
    assert flat.label == "YES"
    # logprobs requested but no top_logprobs: the chosen token alone still has a
    # probability, which is enough for a two-label decision.
    chosen = llm_decision.choose(
        feature="unit", labels=("YES", "NO"), system_prompt="s", user_prompt="u",
        transport=_transport(_body(top, nest="chosen_only")))
    assert chosen.label == "YES"
    assert chosen.probs == {"YES": 1.0}


# ── fail-loud (R-16 exit criterion) ─────────────────────────────────────────


def test_endpoint_without_logprobs_fails_loud_when_the_tier_is_enabled(decision_env):
    """R-16: an endpoint that cannot return probabilities must NOT be degraded
    past silently — a fabricated gate probability is worse than no gate."""
    with pytest.raises(llm_decision.LogprobsUnsupportedError) as excinfo:
        llm_decision.choose(
            feature="unit", labels=("YES", "NO"), system_prompt="s",
            user_prompt="u", transport=_transport(_body(None)))
    assert "no logprobs" in str(excinfo.value)
    assert _metric("agentops_llm_decision_errors_total",
                   {"feature": "unit", "code": "no_logprobs"}) >= 1.0


def test_anthropic_provider_is_refused_before_any_request(monkeypatch, decision_env):
    """The Messages API exposes no logprobs, so the tier refuses the provider
    rather than inventing a probability from free text."""
    monkeypatch.setenv("LLM_PROVIDER_DECISION", "anthropic")
    called: list[dict] = []
    with pytest.raises(llm_decision.LogprobsUnsupportedError):
        llm_decision.choose(
            feature="unit", labels=("YES", "NO"), system_prompt="s",
            user_prompt="u",
            transport=_transport(_body([{"token": "YES", "logprob": -0.1}]),
                                 capture=called))
    assert called == [], "no request may be sent to a provider without logprobs"


@pytest.mark.parametrize("value", ["", "   "])
def test_enabled_tier_without_a_base_url_fails_loud(monkeypatch, decision_env, value):
    """Fail-safe config: an enabled tier with no endpoint must NOT inherit the
    shared localhost-ollama default, or the gate would degrade on every turn
    while the operator believed it was live."""
    monkeypatch.setenv("LLM_BASE_URL_DECISION", value)
    from services.api import config_llm

    assert config_llm.get_decision_tier_config()["base_url"] == ""
    with pytest.raises(llm_decision.LogprobsUnsupportedError):
        llm_decision.choose(feature="unit", labels=("YES", "NO"),
                            system_prompt="s", user_prompt="u")


def test_unset_base_url_also_fails_loud(monkeypatch, decision_env):
    monkeypatch.delenv("LLM_BASE_URL_DECISION", raising=False)
    with pytest.raises(llm_decision.LogprobsUnsupportedError):
        llm_decision.choose(feature="unit", labels=("YES", "NO"),
                            system_prompt="s", user_prompt="u")


def test_no_label_in_the_top_k_is_a_protocol_error(decision_env):
    with pytest.raises(llm_decision.DecisionProtocolError):
        llm_decision.choose(
            feature="unit", labels=("YES", "NO"), system_prompt="s",
            user_prompt="u",
            transport=_transport(_body([{"token": "Peut", "logprob": -0.1},
                                        {"token": "être", "logprob": -0.4}],
                                       content="Peut")))


# ── disabled + availability ─────────────────────────────────────────────────


def test_disabled_by_default_so_callers_degrade(monkeypatch):
    """DEFAULT OFF (spec T-13): no GPU/license decision exists yet."""
    for name in ("LLM_DECISION_ENABLED", "LLM_PROVIDER_DECISION",
                 "LLM_BASE_URL_DECISION", "LLM_MODEL_DECISION"):
        monkeypatch.delenv(name, raising=False)
    assert llm_decision.enabled() is False
    with pytest.raises(llm_decision.DecisionDisabledError):
        llm_decision.choose(feature="unit", labels=("YES", "NO"),
                            system_prompt="s", user_prompt="u")


@pytest.mark.parametrize("raw", ["1", "true", "TRUE", " yes ", "on"])
def test_every_documented_truthy_spelling_enables_the_tier(monkeypatch, raw):
    monkeypatch.setenv("LLM_DECISION_ENABLED", raw)
    assert llm_decision.enabled() is True


@pytest.mark.parametrize("raw", ["0", "false", "no", "off", "", "   ", "maybe"])
def test_anything_else_leaves_the_tier_disabled(monkeypatch, raw):
    monkeypatch.setenv("LLM_DECISION_ENABLED", raw)
    assert llm_decision.enabled() is False


def test_http_error_is_an_availability_fault(decision_env):
    with pytest.raises(llm_decision.DecisionUnavailableError):
        llm_decision.choose(
            feature="unit", labels=("YES", "NO"), system_prompt="s",
            user_prompt="u",
            transport=_transport({"error": "boom"}, status=503))


def test_transport_failure_is_an_availability_fault(decision_env):
    def handle(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(llm_decision.DecisionUnavailableError):
        llm_decision.choose(feature="unit", labels=("YES", "NO"),
                            system_prompt="s", user_prompt="u",
                            transport=httpx.MockTransport(handle))


def test_empty_label_set_is_a_programming_error(decision_env):
    with pytest.raises(ValueError):
        llm_decision.choose(feature="unit", labels=(), system_prompt="s",
                            user_prompt="u")


# ── preflight ───────────────────────────────────────────────────────────────


def test_preflight_is_a_noop_when_the_tier_is_disabled(monkeypatch):
    monkeypatch.delenv("LLM_DECISION_ENABLED", raising=False)
    assert llm_decision.preflight() is False


def test_preflight_passes_against_a_logprobs_endpoint(decision_env):
    top = [{"token": "YES", "logprob": -0.01}, {"token": "NO", "logprob": -4.0}]
    assert llm_decision.preflight(transport=_transport(_body(top))) is True


def test_preflight_fails_loud_against_an_endpoint_without_logprobs(decision_env):
    with pytest.raises(llm_decision.LogprobsUnsupportedError):
        llm_decision.preflight(transport=_transport(_body(None)))


# ── observability ───────────────────────────────────────────────────────────


def test_latency_and_outcome_are_measured_for_every_call(decision_env):
    before = _metric("agentops_llm_decision_total",
                     {"feature": "obs", "status": "ok"})
    llm_decision.choose(
        feature="obs", labels=("YES", "NO"), system_prompt="s", user_prompt="u",
        transport=_transport(_body([{"token": "YES", "logprob": -0.1}])))
    assert _metric("agentops_llm_decision_total",
                   {"feature": "obs", "status": "ok"}) == before + 1
    assert REGISTRY.get_sample_value(
        "agentops_llm_decision_seconds_count", {"feature": "obs"}) >= 1.0
