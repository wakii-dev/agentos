"""Decision tier — closed-choice answers with a PROBABILITY read from logprobs.

ADR-0049 / spec R-13, R-15, R-16, T-12. This is the *Validation* harness
component (``rules.md`` §0): reliability comes from a typed, bounded
output plus a deterministic threshold, NOT from persuading a generative model to
be accurate. The model may only pick from a closed label set, and the number the
caller thresholds on is the model's own token probability.

    from services.runtime.ai import llm_decision

    p = llm_decision.judge_yes_no(feature="evidence_gate",
                                  system_prompt=RULES, user_prompt=question)

Why this is NOT part of :class:`~services.runtime.ai.llm_service.LLMService`:
that gateway is the single door for *generation* (retry, prompt caching, circuit
breaker, streaming) and its two providers disagree about logprobs — the Anthropic
Messages API exposes none at all. A decision call is a different shape: one
token, temperature 0, no retries worth the latency, and its whole value is the
``logprobs`` block. It still writes ``ai_invocations`` through the shared audit
writer, so cost/audit stay uniform (the bake-off reads cost from that table).

**Fail-loud (R-16 exit criterion).** When the tier is ENABLED but the endpoint
returns no ``logprobs``, :class:`LogprobsUnsupportedError` is raised — at the
first call and by :func:`preflight` at startup. A silently invented probability
would make the evidence gate a coin toss, which is worse than no gate.

Wire shape, Context7-verified 2026-10-09:

* **vLLM** (``docs.vllm.ai`` stable, ``entrypoints/openai/chat_completion``):
  request ``{logprobs: bool, top_logprobs: int}`` — the validator rejects a
  negative ``top_logprobs`` other than ``-1``; logprobs are only produced when
  ``request.logprobs and request.top_logprobs is not None``. Response
  ``choices[0].logprobs.content[i] = {token, logprob, bytes, top_logprobs:
  [{token, logprob, bytes}]}`` with ``logprob`` clamped at ``-9999.0``.
* **ollama** (``openai/openai.go`` ``ChatCompletionRequest``): the
  OpenAI-compat struct carries ``Logprobs *bool`` + ``TopLogprobs int``;
  ``api/types.go`` documents the valid range as 0-20. An ollama build predating
  those fields ignores them and answers WITHOUT a logprobs block — exactly the
  case the fail-loud path exists for.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass
from typing import Any, Sequence

import httpx

logger = logging.getLogger("agentops.runtime.ai.llm_decision")

#: A decision answer is ONE token: the label's first token carries the whole
#: probability mass we threshold on, and generating more only costs latency.
MAX_TOKENS = 1

#: Greedy decoding — a decision must be reproducible for the same input.
TEMPERATURE = 0.0

#: Bounded timeouts. A decision call is on the critical path of a user turn, so
#: the read budget is a fraction of the generation client's 180 s: a decision
#: model that needs longer than this is not usable as a gate, and the caller's
#: degrade path is better than a hung turn.
DEFAULT_TIMEOUT = httpx.Timeout(connect=2.0, read=10.0, write=5.0, pool=5.0)

YES = "YES"
NO = "NO"

#: ``model_tier`` stamped on the ``ai_invocations`` row so the bake-off can tell
#: decision spend apart from generation spend.
AUDIT_TIER = "decision"


# ── errors ───────────────────────────────────────────────────────────────────


class DecisionError(RuntimeError):
    """Base: a decision call could not produce a probability."""


class DecisionDisabledError(DecisionError):
    """The decision tier is not enabled (``LLM_DECISION_ENABLED``) — degrade."""


class LogprobsUnsupportedError(DecisionError):
    """The endpoint answered WITHOUT logprobs while the tier is enabled.

    A CONFIGURATION fault, not an availability one: the deploy pointed the
    decision tier at an endpoint (or a provider — Anthropic) that cannot return
    token probabilities. Callers must let this surface (R-16), not degrade past
    it, otherwise a mis-deploy looks like a working gate.
    """


class DecisionUnavailableError(DecisionError):
    """Transport/HTTP failure talking to the decision endpoint — degrade."""


class DecisionProtocolError(DecisionError):
    """Logprobs came back but none of the closed labels is in the top-k."""


# ── result ───────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class DecisionResult:
    """One decision: the winning ``label`` and the full normalised distribution.

    ``probs`` is normalised over the LABELS that appeared in the top-k, so it
    sums to 1.0 and is directly comparable to a threshold. ``raw_mass`` keeps the
    unnormalised total before normalisation — a value far below 1.0 means the
    model spent most of its probability on tokens outside the label set, which is
    the signal that a prompt (or a model) is unsuitable.
    """

    label: str
    probs: dict[str, float]
    raw_mass: float
    model: str
    latency_ms: float

    def p(self, label: str) -> float:
        return float(self.probs.get(label, 0.0))


# ── config + fail-loud probe ─────────────────────────────────────────────────

_probe_lock = threading.Lock()
#: ``base_url|model`` → the probe verdict, so the fail-loud check costs one call
#: per process per endpoint instead of one per user turn. Keyed by the endpoint so
#: a config change (new ConfigMap → new pod, or a monkeypatched env in a test)
#: re-probes instead of trusting a stale verdict.
_probed: dict[str, bool] = {}


def tier_config() -> dict[str, Any]:
    """The resolved decision tier (``services.api.config_llm``). Read at CALL
    time so a ConfigMap change is picked up by the next call, and so a test can
    monkeypatch the environment."""
    from services.api.config_llm import get_decision_tier_config

    return dict(get_decision_tier_config())


def enabled() -> bool:
    """Whether a decision model is deployed. ``False`` ⇒ callers degrade."""
    return bool(tier_config().get("enabled"))


def reset_probe_cache() -> None:
    """Forget the per-endpoint logprobs verdicts (tests / after a config change)."""
    with _probe_lock:
        _probed.clear()


def preflight(*, transport: httpx.BaseTransport | None = None) -> bool:
    """Prove the configured endpoint returns logprobs. Startup hook (R-16).

    Returns ``False`` when the tier is disabled (nothing to check — degrade mode
    is a supported state). Raises :class:`LogprobsUnsupportedError` when the tier
    is enabled but the endpoint cannot answer with token probabilities, and
    :class:`DecisionUnavailableError` when it cannot be reached at all.
    """
    cfg = tier_config()
    if not cfg.get("enabled"):
        logger.info("llm_decision: tier disabled — degrade mode (no decision model)")
        return False
    choose(
        feature="preflight", labels=(YES, NO),
        system_prompt="Answer with exactly one word: YES or NO.",
        user_prompt="Is 1 + 1 equal to 2? Answer YES or NO.",
        transport=transport,
    )
    return True


# ── the call ─────────────────────────────────────────────────────────────────


def _request_payload(cfg: dict[str, Any], system_prompt: str,
                     user_prompt: str) -> dict[str, Any]:
    """The closed-choice request body (see module docstring for provenance)."""
    messages: list[dict[str, str]] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": user_prompt})
    return {
        "model": cfg["model"],
        "messages": messages,
        "max_tokens": MAX_TOKENS,
        "temperature": TEMPERATURE,
        "stream": False,
        "logprobs": True,
        "top_logprobs": int(cfg["top_logprobs"]),
    }


def _top_logprobs(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The first generated token's top-k alternatives, or ``[]`` when the
    endpoint produced no logprobs block (→ fail-loud at the caller).

    Tolerant about WHERE the block sits because the two servers nest it
    differently in practice: vLLM/OpenAI put it at ``choices[0].logprobs.content``
    (a list of per-token entries, each with its own ``top_logprobs``); a flat
    ``choices[0].logprobs.top_logprobs`` list is accepted as well. Anything else
    counts as "no logprobs".
    """
    choices = data.get("choices") or []
    if not choices:
        return []
    block = (choices[0] or {}).get("logprobs")
    if not isinstance(block, dict):
        return []
    content = block.get("content")
    if isinstance(content, list) and content:
        first = content[0]
        if isinstance(first, dict):
            top = first.get("top_logprobs")
            if isinstance(top, list) and top:
                return [t for t in top if isinstance(t, dict)]
            # logprobs requested without top_logprobs: the chosen token alone
            # still carries a probability, which is enough for a 2-label choice.
            if "logprob" in first:
                return [first]
    flat = block.get("top_logprobs")
    if isinstance(flat, list) and flat:
        return [t for t in flat if isinstance(t, dict)]
    return []


def _norm(token: str) -> str:
    return (token or "").strip().upper()


def label_probabilities(
    top: Sequence[dict[str, Any]], labels: Sequence[str],
) -> tuple[dict[str, float], float]:
    """Map top-k token logprobs onto a closed label set.

    A top-k entry votes for a label when the label STARTS WITH the entry's
    normalised token (``"Y"``/``" YES"``/``"YES"`` all vote for ``YES``) — the
    label's first token is what ``max_tokens=1`` produced, and tokenizers differ
    about leading spaces and word splitting. The best (highest) matching entry
    wins per label, so a label split across several tokens is not double-counted.

    Returns ``(probs, raw_mass)``: ``probs`` normalised over the matched labels
    and ``raw_mass`` their total BEFORE normalisation.
    """
    best: dict[str, float] = {}
    for entry in top:
        token = _norm(str(entry.get("token", "")))
        if not token:
            continue
        try:
            prob = math.exp(float(entry["logprob"]))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        for label in labels:
            if _norm(label).startswith(token) and prob > best.get(label, 0.0):
                best[label] = prob
    raw_mass = sum(best.values())
    if raw_mass <= 0.0:
        return {}, 0.0
    return {label: value / raw_mass for label, value in best.items()}, raw_mass


def _post(cfg: dict[str, Any], payload: dict[str, Any], *,
          timeout: httpx.Timeout | float | None,
          transport: httpx.BaseTransport | None) -> dict[str, Any]:
    """One POST to ``{base_url}/chat/completions``; http/transport faults become
    :class:`DecisionUnavailableError` (the degradable kind)."""
    base_url = str(cfg.get("base_url") or "").strip()
    if not base_url:
        raise LogprobsUnsupportedError(
            "decision tier is enabled but LLM_BASE_URL_DECISION is empty — "
            "only an OpenAI-compatible endpoint can return logprobs")
    headers = {"Content-Type": "application/json"}
    api_key = str(cfg.get("api_key") or "")
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    kwargs: dict[str, Any] = {"timeout": timeout or DEFAULT_TIMEOUT}
    if transport is not None:
        kwargs["transport"] = transport
    try:
        with httpx.Client(**kwargs) as client:
            resp = client.post(base_url.rstrip("/") + "/chat/completions",
                               json=payload, headers=headers)
            resp.raise_for_status()
            return dict(resp.json())
    except httpx.HTTPStatusError as exc:
        raise DecisionUnavailableError(
            f"decision endpoint returned HTTP {exc.response.status_code}") from exc
    except httpx.RequestError as exc:
        raise DecisionUnavailableError(
            f"decision endpoint unreachable: {type(exc).__name__}") from exc
    except ValueError as exc:  # non-JSON body
        raise DecisionUnavailableError(
            "decision endpoint returned a non-JSON body") from exc


def _audit(feature: str, cfg: dict[str, Any], data: dict[str, Any],
           latency_ms: float, status: str, error_code: str | None = None) -> None:
    """Write the ``ai_invocations`` row (cost/audit parity with generation)."""
    from .audit import record_ai_invocation
    from .llm_cost import estimate_cost_usd

    raw_usage = data.get("usage") or {}
    usage = {
        "input_tokens": int(raw_usage.get("prompt_tokens", 0) or 0),
        "output_tokens": int(raw_usage.get("completion_tokens", 0) or 0),
        "cache_read": 0, "cache_creation": 0,
    }
    record_ai_invocation(
        feature=f"decision.{feature}", model=str(cfg.get("model") or ""),
        model_tier=AUDIT_TIER,
        input_tokens=usage["input_tokens"], output_tokens=usage["output_tokens"],
        cost_usd=estimate_cost_usd(str(cfg.get("model") or ""), usage,
                                   provider=str(cfg.get("provider") or "")),
        latency_ms=int(latency_ms), status=status, error_code=error_code,
    )


def _observe(feature: str, elapsed_s: float, status: str,
             code: str | None = None) -> None:
    """Latency + outcome for every decision call (code-health: an external call
    needs a latency metric AND an error counter). Best-effort: metrics must never
    break a user turn."""
    try:
        from .metrics import DECISION_CALLS, DECISION_ERRORS, DECISION_LATENCY

        DECISION_LATENCY.labels(feature=feature).observe(max(0.0, elapsed_s))
        DECISION_CALLS.labels(feature=feature, status=status).inc()
        if code:
            DECISION_ERRORS.labels(feature=feature, code=code).inc()
    except Exception:  # noqa: BLE001 - observability is never load-bearing
        logger.debug("llm_decision: metric emit failed", exc_info=True)


def choose(
    *,
    feature: str,
    labels: Sequence[str],
    system_prompt: str,
    user_prompt: str,
    timeout: httpx.Timeout | float | None = None,
    transport: httpx.BaseTransport | None = None,
) -> DecisionResult:
    """Pick one of ``labels`` and return the probability of each.

    ``transport`` is the test seam: it lets a test drive the REAL request/parse
    path over an ``httpx.MockTransport`` instead of a fake client.

    Raises :class:`DecisionDisabledError` when no decision model is deployed,
    :class:`LogprobsUnsupportedError` when the endpoint cannot return token
    probabilities (R-16 — never degraded past), :class:`DecisionUnavailableError`
    on a transport/HTTP fault and :class:`DecisionProtocolError` when no label
    appears in the returned top-k.
    """
    if not labels:
        raise ValueError("choose() requires a non-empty closed label set")
    cfg = tier_config()
    if not cfg.get("enabled"):
        _observe(feature, 0.0, "degraded")
        raise DecisionDisabledError(
            "decision tier disabled (LLM_DECISION_ENABLED unset) — use the "
            "caller's degrade path")
    if cfg.get("provider") != "openai_compat":
        _observe(feature, 0.0, "error", "provider_without_logprobs")
        raise LogprobsUnsupportedError(
            f"decision provider {cfg.get('provider')!r} cannot return logprobs; "
            "set LLM_PROVIDER_DECISION=openai_compat")

    start = time.perf_counter()
    try:
        data = _post(cfg, _request_payload(cfg, system_prompt, user_prompt),
                     timeout=timeout, transport=transport)
    except DecisionError as exc:
        elapsed = time.perf_counter() - start
        _observe(feature, elapsed, "error", type(exc).__name__)
        _audit(feature, cfg, {}, elapsed * 1000, "error", type(exc).__name__)
        raise

    elapsed = time.perf_counter() - start
    top = _top_logprobs(data)
    endpoint = f"{cfg.get('base_url')}|{cfg.get('model')}"
    if not top:
        _observe(feature, elapsed, "error", "no_logprobs")
        _audit(feature, cfg, data, elapsed * 1000, "error", "no_logprobs")
        with _probe_lock:
            _probed[endpoint] = False
        raise LogprobsUnsupportedError(
            f"decision endpoint {cfg.get('base_url')!r} (model "
            f"{cfg.get('model')!r}) returned no logprobs — the decision tier "
            "cannot be used for gating; disable LLM_DECISION_ENABLED or point it "
            "at a logprobs-capable server (vLLM, ollama >= the logprobs release)")
    with _probe_lock:
        _probed[endpoint] = True

    probs, raw_mass = label_probabilities(top, labels)
    if not probs:
        _observe(feature, elapsed, "error", "no_label_in_topk")
        _audit(feature, cfg, data, elapsed * 1000, "error", "no_label_in_topk")
        raise DecisionProtocolError(
            "none of the labels "
            f"{list(labels)} appeared in the top-{cfg.get('top_logprobs')} tokens")

    _observe(feature, elapsed, "ok")
    _audit(feature, cfg, data, elapsed * 1000, "success")
    winner = max(probs, key=lambda label: probs[label])
    return DecisionResult(
        label=winner, probs=probs, raw_mass=raw_mass,
        model=str(cfg.get("model") or ""), latency_ms=elapsed * 1000)


def judge_yes_no(
    *,
    feature: str,
    system_prompt: str,
    user_prompt: str,
    timeout: httpx.Timeout | float | None = None,
    transport: httpx.BaseTransport | None = None,
) -> float:
    """``P(YES)`` for a yes/no question — the shape the evidence gate needs."""
    result = choose(
        feature=feature, labels=(YES, NO), system_prompt=system_prompt,
        user_prompt=user_prompt, timeout=timeout, transport=transport)
    return result.p(YES)


__all__ = [
    "AUDIT_TIER", "DEFAULT_TIMEOUT", "MAX_TOKENS", "NO", "TEMPERATURE", "YES",
    "DecisionDisabledError", "DecisionError", "DecisionProtocolError",
    "DecisionResult", "DecisionUnavailableError", "LogprobsUnsupportedError",
    "choose", "enabled", "judge_yes_no", "label_probabilities", "preflight",
    "reset_probe_cache", "tier_config",
]
