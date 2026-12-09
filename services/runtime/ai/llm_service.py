"""Centralised LLM service with model routing, retry, caching, and circuit breaker."""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field, replace
from typing import Any

import httpx

from .llm_cost import estimate_cost_usd

# ── Model routing ───────────────────────────────────────────────────────────

from services.api.config import get_llm_model, get_llm_tier_config  # noqa: E402  (late import: feeds the module-level model-routing constants below)

MODEL_LIGHT = get_llm_model("light")
MODEL_STANDARD = get_llm_model("standard")
MODEL_HEAVY = get_llm_model("heavy")

_TIER_MAP: dict[str, str] = {
    "light": MODEL_LIGHT,
    "standard": MODEL_STANDARD,
    "heavy": MODEL_HEAVY,
    # Stage-4: the multimodal (vision-language) routing tier. Resolved lazily via
    # get_llm_model so a deploy can point it at a vLLM VL / gemma-VL by config.
    "vision": get_llm_model("vision"),
}

_VALID_TIERS = ("light", "standard", "heavy", "vision", "guard", "faq")  # faq: ADR-0084 opt-in

# Provider id the gateway dispatches on (mirrors config_infra): openai_compat = ollama/vLLM.
_LLM_PROVIDER_OPENAI_COMPAT = "openai_compat"
from .llm_feature_tier import (  # noqa: E402  (tier data; _FEATURE_TIER kept for tests)
    FEATURE_TIER as _FEATURE_TIER, check_opt_in_route as _check_opt_in_route,
    opt_in_tier as _opt_in_tier)

def _resolve_tier(feature: str, model_tier: str, tenant_id: str | None = None) -> str:
    """Resolve the routing TIER name ('light'|'standard'|'heavy') for a call.

    An explicit ``model_tier`` (not 'auto') wins. For ``model_tier='auto'`` the
    tier comes from the per-feature map, overridable per-tenant via the
    ``llm.feature_tier.<feature>`` tenant_config key (sot-closeout A1). Any
    unknown value falls back to 'standard' (fail-safe)."""
    if model_tier != "auto":
        return model_tier if model_tier in _VALID_TIERS else "standard"
    default_tier = _FEATURE_TIER.get(feature, "standard")
    tier = _feature_tier_for(feature, default_tier, tenant_id)
    return tier if tier in _VALID_TIERS else "standard"


def _resolve_tier_config(feature: str, model_tier: str, tenant_id: str | None = None) -> tuple[str, dict[str, str]]:
    """Resolve ``(tier_name, {provider, base_url, model})`` for a call — the single
    place the gateway learns WHICH provider + model to use, purely from config."""
    tier = _resolve_tier(feature, model_tier, tenant_id)
    return tier, get_llm_tier_config(tier)


def _resolve_model(feature: str, model_tier: str, tenant_id: str | None = None) -> str:
    """Resolve the concrete model id for a call (back-compat shim over
    :func:`_resolve_tier_config`). Kept because ``llm_streaming`` and
    ``llm_generate`` import it directly."""
    return _resolve_tier_config(feature, model_tier, tenant_id)[1]["model"]


def _feature_tier_for(feature: str, default_tier: str, tenant_id: str | None) -> str:
    """Per-tenant dedicated-tier opt-in (ADR-0084, read fail-loud) → ``tenant_config``
    override ``llm.feature_tier.<f>`` → the code default (override read error → default)."""
    real_tenant = tenant_id if tenant_id and tenant_id != "__default__" else None
    if real_tenant is None:
        return default_tier
    if dedicated := _opt_in_tier(feature, real_tenant):
        return dedicated
    try:
        from services.api.config import llm_feature_tier
        return llm_feature_tier(feature, default_tier, real_tenant)
    except Exception:  # noqa: BLE001 - fail-safe: config read error → code default
        return default_tier


# ── Re-exports from the extracted helper modules (500-LOC guardrail) ─────────
# Kept importable HERE so existing call sites keep resolving unchanged:
#   errors: ``from ...llm_service import LLMUnavailableError`` (many modules)
#   metrics: ``svc._bump_metric`` / ``svc._observe_call`` (llm_streaming), tests
#   breaker: ``svc._check_breaker`` / ``_breakers`` / ``_breaker_lock``
from .llm_errors import BreakerOpenError, LLMUnavailableError  # noqa: E402,F401
from .llm_metrics_obs import (  # noqa: E402,F401
    _LLM_INVOCATION_COUNT, _bump_metric, _metrics_lock, _observe_call, get_invocation_stats,
)
from .llm_breaker import (  # noqa: E402,F401
    _BREAKER_COOLDOWN, _BREAKER_THRESHOLD, _breaker_lock, _breakers,
    _check_breaker, _get_breaker_redis, _record_failure, _record_success,
)
from .llm_concurrency import llm_slot  # noqa: E402  (TD-0313: bound concurrent blocking LLM calls)


# ── Response dataclass ──────────────────────────────────────────────────────


@dataclass(frozen=True)
class LLMResponse:
    text: str
    model: str
    usage: dict[str, int] = field(default_factory=dict)
    latency_ms: float = 0.0
    fallback: bool = False
    raw_response: Any = None
    tool_input: dict[str, Any] | None = None
    cost_usd: float = 0.0
    #: The resolved provider ('anthropic' | 'openai_compat'). Carried so a
    #: DOWNSTREAM re-estimate (e.g. the redaction gateway's cost fallback) stays
    #: provider-aware: a self-hosted call's authoritative cost is 0.0 (ADR-0057),
    #: and recomputing it without the provider would mis-price it at Sonnet rates.
    provider: str = ""
    #: The tier's tool-use capability (``config_llm._llm_anthropic_knob``: forced | auto), so
    #: the structured-output recovery reads what THIS call ran with (#2306).
    tool_mode: str = "forced"


_MAX_RETRIES = 3  # ── retry logic
_RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


def _is_retryable(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    if status is None:
        # anthropic SDK uses status_code on APIStatusError
        response = getattr(exc, "response", None)
        if response is not None:
            status = getattr(response, "status_code", None)
    return status in _RETRYABLE_STATUSES if status else False


# ── Health check ────────────────────────────────────────────────────────────

# Note: tuple assignment is atomic in CPython; no lock needed for read-after-write safety
_health_cache: tuple[bool, float] | None = None
_HEALTH_TTL = 30.0


# ── LLMService ──────────────────────────────────────────────────────────────


class LLMService:
    """Centralised LLM gateway with model routing, prompt caching, retry, and circuit breaker."""

    def __init__(self, *, api_key: str | None = None):
        from services.api.config import settings
        self._api_key = api_key or settings.anthropic_api_key

    def _client(self):
        import anthropic
        return anthropic.Anthropic(
            api_key=self._api_key,
            timeout=httpx.Timeout(connect=5.0, read=90.0, write=90.0, pool=90.0),
        )

    def _invoke_anthropic(
        self, *, model: str, system_prompt: str, user_prompt: str,
        tools: list | None, tool_choice: dict | None, cache_static: bool,
        history: list[dict[str, Any]] | None, max_tokens: int, temperature: float | None,
        images: list[str] | None = None, tier_cfg: dict | None = None,
    ) -> tuple[str, dict, Any]:
        """The Anthropic Messages path (unchanged behaviour): prompt-caching on the
        static system + last tool, dynamic user message never cached. When ``images``
        is given (Stage-4 vision) the user message becomes a content array of a text
        block + base64 ``image`` blocks (fetched via the shared SSRF-guarded helper);
        ``images=None`` keeps the plain-string user message UNCHANGED."""
        if cache_static:
            system: Any = [
                {"type": "text", "text": system_prompt, "cache_control": {"type": "ephemeral"}}
            ]
        else:
            system = system_prompt

        tool_kwargs: dict[str, Any] = {}
        if tools:
            if cache_static:
                cached_tools = []
                for i, t in enumerate(tools):
                    tool_copy = dict(t)
                    if i == len(tools) - 1:
                        tool_copy["cache_control"] = {"type": "ephemeral"}
                    cached_tools.append(tool_copy)
                tool_kwargs["tools"] = cached_tools
            else:
                tool_kwargs["tools"] = tools

        messages: list[dict[str, Any]] = list(history or [])
        user_message: Any = user_prompt
        if images:
            from .image_fetch import build_anthropic_image_blocks

            blocks = build_anthropic_image_blocks(images)
            if blocks:
                user_message = [{"type": "text", "text": user_prompt}, *blocks]
        messages.append({"role": "user", "content": user_message})

        kwargs: dict[str, Any] = {
            "model": model, "max_tokens": max_tokens,
            "system": system, "messages": messages, **tool_kwargs,
        }
        if tool_choice:
            kwargs["tool_choice"] = tool_choice
        from .llm_anthropic_tools import anthropic_sampling, response_text
        kwargs.update(anthropic_sampling(tier_cfg or {}, temperature))  # #2358: tier capability
        resp = self._client().messages.create(**kwargs)
        text = response_text(resp)
        usage_obj = getattr(resp, "usage", None)
        usage = {
            "input_tokens": getattr(usage_obj, "input_tokens", 0),
            "output_tokens": getattr(usage_obj, "output_tokens", 0),
            "cache_read": getattr(usage_obj, "cache_read_input_tokens", 0),
            "cache_creation": getattr(usage_obj, "cache_creation_input_tokens", 0),
        }
        return text, usage, resp

    def _invoke_openai_compat(
        self, *, tier_cfg: dict, system_prompt: str, user_prompt: str,
        history: list[dict[str, Any]] | None, max_tokens: int,
        tools: list | None, tool_choice: dict | None, temperature: float | None,
        images: list[str] | None = None, response_format: dict | None = None,
    ) -> tuple[str, dict, Any]:
        """The OpenAI-compatible path (ollama / vLLM) via httpx. The endpoint auth
        (if any) comes from the tier config's ``api_key`` — NEVER the anthropic key.
        ``images`` (Stage-4 vision) are delivered per the tier's ``image_mode``.

        ``response_format`` is sent only as ``json_schema`` to a tier with that capability
        (ADR-0092); otherwise DROPPED (TD-0310, ollama 501) and the tolerant parser in
        ``llm_structured_fallback`` recovers JSON. ``tier_cfg["timeout"]`` = per-call read timeout."""
        from .llm_openai_compat import invoke_openai_compat
        from .llm_structured_fallback import wire_response_format
        return invoke_openai_compat(
            base_url=tier_cfg["base_url"], model=tier_cfg["model"],
            api_key=tier_cfg.get("api_key") or None,
            system_prompt=system_prompt, user_prompt=user_prompt, history=history,
            max_tokens=max_tokens, response_format=wire_response_format(tier_cfg, response_format),
            tools=tools, tool_choice=tool_choice, temperature=temperature,
            images=images, image_mode=tier_cfg.get("image_mode", "auto"),
            extra_body=tier_cfg.get("extra_body") or None, timeout=tier_cfg.get("timeout"),
            image_tokens=tier_cfg.get("image_tokens"),  # ocr-core-quality R-2
        )

    def complete(
        self,
        *,
        feature: str,
        system_prompt: str,
        user_prompt: str,
        model_tier: str = "auto",
        tools: list | None = None,
        tool_choice: dict[str, str] | None = None,
        response_format: dict | None = None,
        cache_static: bool = True,
        idempotency_key: str | None = None,
        metadata: dict | None = None,
        history: list[dict[str, Any]] | None = None,
        max_tokens: int = 4096,
        temperature: float | None = None,
        images: list[str] | None = None,
        timeout: float | None = None,
        image_tokens: int | None = None,  # vision budget (image_budget); anthropic ignores it
    ) -> LLMResponse:
        from .dataset_gate import verify_synthetic_dataset
        # Honour a per-tenant ai.synthetic_only override when the call carries a
        # tenant (config-sot P3). A blank/"__default__" tenant → global resolution.
        _gate_tenant = (metadata or {}).get("tenant_id") or None
        verify_synthetic_dataset(metadata, tenant_id=_gate_tenant)

        tenant_id = (metadata or {}).get("tenant_id", "__default__")
        # The tier config is the SINGLE place the gateway learns provider+model —
        # dispatch (anthropic vs openai_compat) is driven purely by config so a
        # deploy swaps ollama ↔ vLLM ↔ Anthropic with no code change.
        _tier, tier_cfg = _resolve_tier_config(feature, model_tier, tenant_id)
        _check_opt_in_route(_tier, model_tier, metadata)  # ADR-0084: before anything is sent
        from .llm_data_class_guard import check_call  # GOV2: personal data ⇒ self-hosted tier
        check_call(_tier, feature)
        model, provider = tier_cfg["model"], tier_cfg["provider"]
        tier_cfg = {**tier_cfg, "timeout": timeout} if timeout else tier_cfg  # openai_compat only
        tier_cfg = tier_cfg if image_tokens is None else {**tier_cfg, "image_tokens": image_tokens}
        _check_breaker(tenant_id)
        with llm_slot(feature):  # TD-0313: cap concurrent LLM calls (keeps /health responsive)
            t0 = time.time()
            deadline = t0 + timeout if timeout else None  # TD-0349: timeout = whole-call budget
            last_exc: Exception | None = None
            for attempt in range(_MAX_RETRIES):
                try:
                    if provider == _LLM_PROVIDER_OPENAI_COMPAT:
                        text, usage, raw = self._invoke_openai_compat(
                            tier_cfg=tier_cfg, system_prompt=system_prompt, user_prompt=user_prompt,
                            history=history, max_tokens=max_tokens,
                            tools=tools, tool_choice=tool_choice, temperature=temperature,
                            images=images, response_format=response_format,
                        )
                    else:
                        from .llm_anthropic_tools import anthropic_tool_request
                        a_system, a_choice = anthropic_tool_request(
                            tier_cfg, system_prompt, tool_choice)  # #2306: tier capability
                        text, usage, raw = self._invoke_anthropic(
                            model=model, system_prompt=a_system, user_prompt=user_prompt,
                            tools=tools, tool_choice=a_choice, cache_static=cache_static,
                            history=history, max_tokens=max_tokens, temperature=temperature,
                            images=images, tier_cfg=tier_cfg,
                        )
                    latency_ms = (time.time() - t0) * 1000

                    _record_success(tenant_id)
                    _bump_metric(feature, model, "ok")
                    # Cost + token observability for EVERY call (the single door to the model).
                    cost_usd = estimate_cost_usd(model, usage, provider=provider)
                    _observe_call(feature, tenant_id, model, usage, cost_usd, latency_ms)

                    self._audit(
                        feature=feature, model=model, model_tier=model_tier,
                        usage=usage, latency_ms=int(latency_ms), status="success", cost_usd=cost_usd,
                        idempotency_key=idempotency_key, metadata={**(metadata or {}), "provider": provider},
                    )

                    return LLMResponse(
                        text=text,
                        model=model,
                        usage=usage,
                        latency_ms=latency_ms,
                        fallback=False,
                        raw_response=raw,
                        cost_usd=cost_usd,
                        provider=provider, tool_mode=tier_cfg.get("tool_choice") or "forced",
                    )
                except Exception as exc:
                    last_exc = exc
                    if not _is_retryable(exc):
                        break
                    pause = min(2 ** attempt * 0.5, 4.0) + random.uniform(0, 0.5)
                    left = None if deadline is None else deadline - time.time() - pause
                    if attempt >= _MAX_RETRIES - 1 or (left is not None and left <= 0):
                        break  # no retry may outlive the caller's ``timeout``
                    time.sleep(pause)
                    tier_cfg = tier_cfg if left is None else {**tier_cfg, "timeout": left}

            # All retries exhausted or non-retryable
            _record_failure(tenant_id)
            _bump_metric(feature, model, "error")

            latency_ms = (time.time() - t0) * 1000
            error_code = str(getattr(last_exc, "status_code", type(last_exc).__name__))
            is_breaker = isinstance(last_exc, BreakerOpenError)
            self._audit(
                feature=feature, model=model, model_tier=model_tier,
                usage={}, latency_ms=int(latency_ms),
                status="circuit_open" if is_breaker else "failure",
                error_code=error_code, fallback=False,
                idempotency_key=idempotency_key, metadata={**(metadata or {}), "provider": provider},
            )

            raise LLMUnavailableError(f"LLM unavailable after {_MAX_RETRIES} attempts: {last_exc}") from last_exc

    def complete_with_tool(
        self,
        *,
        feature: str,
        system_prompt: str,
        user_prompt: str,
        tools: list[dict[str, Any]],
        tool_choice: dict[str, str] | None = None,
        model_tier: str = "auto",
        cache_static: bool = True,
        metadata: dict | None = None,
        max_tokens: int = 4096, temperature: float | None = None,  # None = endpoint default
        json_schema_output: bool = False,
        images: list[str] | None = None,
        image_tokens: int | None = None,
    ) -> LLMResponse:
        """Complete with forced tool_use — returns parsed tool input in LLMResponse.tool_input.

        TD-0310: on openai_compat a forced tool_choice is best-effort (a large schema
        often returns an empty turn), so for that provider an empty ``tool_input`` is
        recovered deterministically — JSON from the content, then one schema-in-prompt
        retry — WITHOUT routing to Anthropic (ADR-0057). An anthropic ``forced`` tier always
        emits the tool; an ``auto`` tier (#2306) gets the same recovery, then fails loud.
        ADR-0092: ``json_schema_output=True`` (caller opt-in) on a tier whose endpoint
        enforces JSON schemas sends the single tool's schema as ``response_format`` instead
        (``llm_structured_fallback.complete_json_schema``); any other tier is unchanged.
        ``images`` (a structured read of an image, document-image-read R-1) go with the
        call AND with its recovery retry — a retry without the image would answer blind.
        """
        from .image_budget import carry_image_tokens
        from .llm_structured_fallback import complete_json_schema, tool_path_input

        svc = carry_image_tokens(self, image_tokens)  # budget rides every follow-up call too
        call = dict(feature=feature, system_prompt=system_prompt, user_prompt=user_prompt,
                    model_tier=model_tier, cache_static=cache_static, metadata=metadata,
                    max_tokens=max_tokens)
        if images:
            call["images"] = list(images)
        if json_schema_output:
            constrained = complete_json_schema(svc, tools=tools, temperature=temperature, **call)
            if constrained is not None:
                return constrained
            from .llm_openai_compat import inline_tool_refs
            tools = inline_tool_refs(tools)  # opt-in callers' model reads the fields (rc1)
        resp = svc.complete(tools=tools, tool_choice=tool_choice, temperature=temperature, **call)
        return replace(resp, tool_input=tool_path_input(
            svc, resp, tools=tools, temperature=temperature, **call))

    def complete_stream(
        self,
        *,
        feature: str,
        system_prompt: str,
        user_prompt: str,
        model_tier: str = "auto",
        tools: list | None = None,
        tool_choice: dict[str, str] | None = None,
        cache_static: bool = True,
        idempotency_key: str | None = None,
        metadata: dict | None = None,
        history: list[dict[str, Any]] | None = None,
        max_tokens: int = 4096,
        temperature: float | None = None,
        mock: bool | None = None,
        mock_text: str | None = None,
    ):
        """Streaming twin of :meth:`complete` — a SYNC generator of event dicts
        (``{'type':'text',...}`` | ``{'type':'tool_use',...}`` | ``{'type':'final',...}``);
        the caller wraps iteration with ``asyncio.to_thread``/an executor.

        Keeps the audit/cost/breaker/metrics bookkeeping of ``complete()`` (via
        ``stream.get_final_message()``); retry applies ONLY before the first
        streamed event — once tokens were yielded a failure re-raises as-is.
        Mock mode (``llm_mock_enabled`` env or ``mock=True``): NO API call — a
        deterministic chunked stream of ``mock_text`` with ``mock=True`` on the
        final event (AC-1.4). Engine lives in ``llm_streaming`` (500-LOC guardrail);
        this method stays the single public door.
        """
        from services.api.config import llm_mock_enabled
        from .llm_streaming import mock_stream, stream_completion

        if llm_mock_enabled(mock):
            return mock_stream(mock_text, feature=feature)
        return stream_completion(
            self,
            feature=feature,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model_tier=model_tier,
            tools=tools,
            tool_choice=tool_choice,
            cache_static=cache_static,
            idempotency_key=idempotency_key,
            metadata=metadata,
            history=history,
            max_tokens=max_tokens, temperature=temperature,
        )

    def _audit(
        self, *, feature: str, model: str, model_tier: str,
        usage: dict, latency_ms: int, status: str, cost_usd: float = 0.0,
        error_code: str | None = None, fallback: bool = False,
        idempotency_key: str | None = None, metadata: dict | None = None,
    ) -> None:
        from .audit import record_ai_invocation
        record_ai_invocation(
            feature=feature,
            model=model,
            model_tier=model_tier,
            input_tokens=usage.get("input_tokens", 0),
            output_tokens=usage.get("output_tokens", 0), cost_usd=cost_usd,
            cache_read_tokens=usage.get("cache_read", 0),
            cache_creation_tokens=usage.get("cache_creation", 0),
            latency_ms=latency_ms,
            status=status,
            error_code=error_code,
            fallback=fallback,
            redaction_policy_key=(metadata or {}).get("redaction_policy_key"),
            redaction_applied=(metadata or {}).get("redaction_applied", False),
            idempotency_key=idempotency_key,
            metadata=metadata,
        )

    def health_check(self) -> bool:
        """HTTP HEAD to Anthropic API with 30s cache."""
        global _health_cache
        now = time.time()
        if _health_cache and (now - _health_cache[1]) < _HEALTH_TTL:
            return _health_cache[0]
        if not self._api_key:
            _health_cache = (False, now)
            return False
        try:
            resp = httpx.head(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": self._api_key, "anthropic-version": "2023-06-01"},
                timeout=2.0,
            )
            result = resp.status_code != 503
        except Exception:
            result = False
        _health_cache = (result, now)
        return result
