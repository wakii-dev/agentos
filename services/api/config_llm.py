"""LLM provider/model routing + image-ingestion env accessors.

Carved VERBATIM out of ``config_infra`` by MR !394 Package 4P so the TLS/browser
config owner fits the mandatory 500-LOC gate before Package 4A adds the shared TLS
context policy. Nothing about behaviour changed: every accessor still reads
``os.environ`` at CALL time and every default is the same literal as before.

This module is part of the CONFIG HOME (it is on the ``os.environ`` allowlist in
``scripts/lint-guardrails.sh``, ``services/tests/test_sot_guard.py`` and
``services/tests/test_config_sot_p5_clean.py``). ``config_infra`` re-exports every
name below, so both the pre-split import path
(``from services.api.config_infra import get_llm_model``) and the
``services.api.config`` surface keep working unchanged.
"""
from __future__ import annotations

import os

# ── LLM provider + model routing (provider-agnostic, per tier) ───────────────
# Each routing tier ('light'|'standard'|'heavy') resolves to a full config dict
# ``{provider, base_url, model}`` so the MODEL IS CHOSEN PURELY BY CONFIG — no
# code change to swap ollama ↔ vLLM ↔ Anthropic. Two providers are supported:
#   - ``anthropic``     : the Claude Messages API (SDK; base_url unused).
#   - ``openai_compat`` : any OpenAI-compatible ``/chat/completions`` endpoint,
#                          which serves BOTH local ollama (http://localhost:11434/v1)
#                          and a deployed vLLM server.
# Per-tier env overrides (a deploy sets these via the helm ConfigMap):
#   LLM_PROVIDER_<TIER>  → 'anthropic' | 'openai_compat'
#   LLM_BASE_URL_<TIER>  → OpenAI-compat base url (ignored for anthropic)
#   LLM_MODEL_<TIER>     → concrete model id
# DEFAULT (no env): ALL tiers → Anthropic Claude — a PROD-SAFE default that works on
# any deploy holding a valid ANTHROPIC_API_KEY (no in-cluster LLM required). To use a
# self-hosted / local OpenAI-compat model (ollama/vLLM qwen) OPT IN explicitly per tier
# via ``LLM_PROVIDER_<TIER>=openai_compat`` (+ ``LLM_BASE_URL_<TIER>`` for a deployed
# vLLM; local ollama uses the localhost default below). Rationale: a localhost-ollama
# default silently fails on any deploy without ollama (Errno 111) → the whole AI surface
# 503s — a local convenience must never be the platform default. The default MODEL
# follows the resolved PROVIDER, so forcing only ``LLM_PROVIDER_STANDARD=openai_compat``
# still yields the correct qwen id (and vice-versa).
_LLM_PROVIDER_ANTHROPIC = "anthropic"
_LLM_PROVIDER_OPENAI_COMPAT = "openai_compat"
_LLM_PROVIDERS = (_LLM_PROVIDER_ANTHROPIC, _LLM_PROVIDER_OPENAI_COMPAT)

_LLM_TIER_DEFAULT_PROVIDER: dict[str, str] = {
    "light": _LLM_PROVIDER_ANTHROPIC,
    "standard": _LLM_PROVIDER_ANTHROPIC,
    "heavy": _LLM_PROVIDER_ANTHROPIC,
    # Stage-4 vision (multimodal) tier — a VL model judges conversations that carry
    # images. Default = Claude (accepts image blocks); OPT IN to a self-hosted VL model
    # (ollama qwen2.5vl / in-cluster vLLM-VL / gemma-VL) via LLM_PROVIDER_VISION=openai_compat
    # + LLM_BASE_URL_VISION (config-only).
    "vision": _LLM_PROVIDER_ANTHROPIC,
    # Decision tier (ADR-0049; spec R-13/R-15/R-16) — a SMALL model answering
    # closed-choice questions ("is this evidence sufficient?", "which intent?")
    # whose probability is read from logprobs. Default provider is
    # ``openai_compat`` because that is the ONLY path that can return logprobs
    # (the Anthropic Messages API exposes none), and ADR-0049 §1 wants a
    # self-hosted vLLM endpoint. The tier is nonetheless DISABLED by default —
    # see :func:`get_decision_tier_config` — so nothing calls it until a deploy
    # opts in.
    "decision": _LLM_PROVIDER_OPENAI_COMPAT,
    # Content-safety tier (spec llm-guardrails T-2) — a SMALL self-hosted model
    # (Gemma 4 E4B) judging input/output against the policy prompt. openai_compat
    # by default (ADR-0057: no Anthropic); its base_url has NO localhost default
    # (see ``_LLM_NO_DEFAULT_BASE_URL_TIERS``) so a mis-deploy fails loud.
    "guard": _LLM_PROVIDER_OPENAI_COMPAT,
}
# Claude model id per tier (the exact strings llm_service previously hard-defaulted
# to — unchanged) used when the tier's provider resolves to ``anthropic``. The
# ``vision`` tier maps to a Claude model that natively accepts image blocks so a
# provider=anthropic override for vision still yields a valid multimodal model id.
_LLM_ANTHROPIC_MODEL: dict[str, str] = {
    "light": "claude-haiku-4-5-20251001",
    "standard": "claude-sonnet-4-6",
    "heavy": "claude-opus-4-7",
    "vision": "claude-sonnet-4-6",
    # Forcing ``LLM_PROVIDER_DECISION=anthropic`` is the "Haiku-as-classifier"
    # bake-off candidate (spec T-12). It yields NO logprobs, so the decision
    # client fails loud on it rather than inventing a probability.
    "decision": "claude-haiku-4-5-20251001",
    # The guard tier defaults to openai_compat (ADR-0057: no Anthropic calls); this
    # entry only prevents a KeyError if an operator FORCES LLM_PROVIDER_GUARD=anthropic.
    "guard": "claude-haiku-4-5-20251001",
}
# OpenAI-compat local default (ollama). vLLM deploys override via LLM_*_<TIER>.
# Text tiers share the qwen3 instruct model; the vision tier needs a VISION-LANGUAGE
# model (qwen2.5vl) — a text model cannot read image_url content. Per-tier override
# via this map; any tier not listed falls back to the text default.
_LLM_OPENAI_COMPAT_DEFAULT_MODEL = "qwen3:30b-a3b-instruct-2507-q4_K_M"
_LLM_OPENAI_COMPAT_DEFAULT_MODEL_BY_TIER: dict[str, str] = {
    "vision": "qwen2.5vl:7b",
    # Content-safety guard model (spec llm-guardrails): Gemma 4 E4B scored 100%/0%
    # on the held-out bake-off (Apache-2.0, ~4B effective). vLLM deploys override
    # via LLM_MODEL_GUARD (google/gemma-4-E4B-it).
    "guard": "gemma4:e4b",
}
_LLM_OPENAI_COMPAT_DEFAULT_BASE_URL = "http://localhost:11434/v1"

# Tiers whose openai_compat base_url must be EXPLICITLY set — they do NOT inherit
# the shared localhost-ollama default. A tier switched on without its endpoint
# would otherwise point every call at a host that rarely runs ollama (Errno 111)
# while the operator believed it was live. The ``guard`` tier (content safety) is
# one: local dev sets LLM_BASE_URL_GUARD to the host-ollama Service
# (values-local.yaml), and a blank base_url makes the gateway fail loud — the same
# posture the decision tier takes for its endpoint.
_LLM_NO_DEFAULT_BASE_URL_TIERS = frozenset({"guard"})

# Tiers with NO code default at all (ADR-0084): provider and model MUST come from
# ``LLM_PROVIDER_<TIER>`` / ``LLM_MODEL_<TIER>`` (+ ``LLM_BASE_URL_<TIER>`` for
# openai_compat). ``faq`` is the per-tenant opt-in route of the ``kb_derive`` feature
# (``llm_feature_tier.FEATURE_OPT_IN_TIER``); it may point at an external provider, so it
# never inherits the Anthropic/localhost defaults of the shared tiers and a half-set
# config fails loud (:class:`LLMTierNotConfiguredError`) instead of silently routing to
# a provider nobody chose.
_LLM_EXPLICIT_TIERS = frozenset({"faq"})


class LLMTierNotConfiguredError(ValueError):
    """An explicit-only tier (:data:`_LLM_EXPLICIT_TIERS`) is used but its env is missing
    or inconsistent. A ``ValueError`` so a per-section caller (``faq_gen``) records it as
    that section's error — loud in logs and the derive report, never a fallback."""


def _explicit_tier_config(tier: str) -> dict:
    """Resolve an explicit-only tier from env, raising on anything missing."""
    t = tier.upper()
    provider = (os.environ.get(f"LLM_PROVIDER_{t}") or "").strip().lower()
    if provider not in _LLM_PROVIDERS:
        raise LLMTierNotConfiguredError(
            f"LLM tier '{tier}' needs LLM_PROVIDER_{t} in {list(_LLM_PROVIDERS)}")
    model = (os.environ.get(f"LLM_MODEL_{t}") or "").strip()
    if not model:
        raise LLMTierNotConfiguredError(f"LLM tier '{tier}' needs LLM_MODEL_{t}")
    base_url = (os.environ.get(f"LLM_BASE_URL_{t}") or "").strip()
    if provider == _LLM_PROVIDER_OPENAI_COMPAT and not base_url:
        raise LLMTierNotConfiguredError(f"LLM tier '{tier}' needs LLM_BASE_URL_{t}")
    extra_body = get_llm_extra_body(tier)
    if provider == _LLM_PROVIDER_ANTHROPIC and extra_body:
        # The anthropic path has no such endpoint field: the knob would be ignored.
        raise LLMTierNotConfiguredError(
            f"LLM_EXTRA_BODY_{t} is openai_compat-only; unset it for provider anthropic")
    image_mode = (os.environ.get(f"LLM_IMAGE_MODE_{t}") or _LLM_IMAGE_MODE_DEFAULT).strip().lower()
    try:
        caps = _llm_anthropic_caps(tier, provider)
    except ValueError as exc:
        raise LLMTierNotConfiguredError(str(exc)) from exc
    return {"provider": provider, "base_url": base_url, "model": model,
            # openai_compat bearer only; the anthropic path reads Settings, never this.
            "api_key": (os.environ.get(f"LLM_API_KEY_{t}") or "").strip(),
            "image_mode": image_mode if image_mode in _LLM_IMAGE_MODES else _LLM_IMAGE_MODE_DEFAULT,
            "extra_body": extra_body, **caps}

# How the openai_compat path delivers image content to the endpoint, per tier:
#   'auto'   — inline (fetch + base64 data URI) when the endpoint is a local ollama
#              (which cannot fetch remote urls itself), else pass the url through
#              (a deployed vLLM VL can fetch the public url directly).
#   'inline' — always fetch + base64 (forces the proven ollama path).
#   'url'    — always pass the raw url through (endpoint fetches it).
# Env override per tier: ``LLM_IMAGE_MODE_<TIER>``. Anthropic ignores this (it uses
# base64 image blocks via the fetch helper regardless).
_LLM_IMAGE_MODE_DEFAULT = "auto"
_LLM_IMAGE_MODES = ("auto", "inline", "url")


def get_llm_tier_config(tier: str) -> dict[str, str]:
    """Resolve the full ``{provider, base_url, model, api_key, image_mode, extra_body,
    structured_output, tool_choice, sampling, effort}`` for an
    LLM routing ``tier`` ('light'|'standard'|'heavy'|'vision').

    Read at CALL time (deploy env / test monkeypatch picked up dynamically). The
    default model follows the resolved provider so a partial override (provider
    only) never yields a provider/model mismatch (e.g. anthropic + a qwen id).
    ``image_mode`` (Stage-4) governs how the openai_compat path delivers images.
    An explicit-only tier (``faq``, ADR-0084) has no defaults and raises
    :class:`LLMTierNotConfiguredError` when its env is incomplete."""
    if tier in _LLM_EXPLICIT_TIERS:
        return _explicit_tier_config(tier)
    if tier not in _LLM_TIER_DEFAULT_PROVIDER:
        tier = "standard"
    t = tier.upper()
    provider = (os.environ.get(f"LLM_PROVIDER_{t}") or _LLM_TIER_DEFAULT_PROVIDER[tier]).strip().lower()
    if provider not in _LLM_PROVIDERS:
        provider = _LLM_TIER_DEFAULT_PROVIDER[tier]
    if provider == _LLM_PROVIDER_ANTHROPIC:
        default_model, default_base = _LLM_ANTHROPIC_MODEL[tier], ""
    else:
        default_model = _LLM_OPENAI_COMPAT_DEFAULT_MODEL_BY_TIER.get(
            tier, _LLM_OPENAI_COMPAT_DEFAULT_MODEL
        )
        default_base = (
            "" if tier in _LLM_NO_DEFAULT_BASE_URL_TIERS
            else _LLM_OPENAI_COMPAT_DEFAULT_BASE_URL
        )
    model = os.environ.get(f"LLM_MODEL_{t}") or default_model
    base_url = (os.environ.get(f"LLM_BASE_URL_{t}") or default_base).strip()
    # Optional bearer for the openai_compat endpoint (vLLM behind auth). Local
    # ollama needs none. SECRET — stays in env; NEVER the anthropic key (which is
    # read from Settings only by the anthropic path), so it can't leak to ollama.
    api_key = (os.environ.get(f"LLM_API_KEY_{t}") or "").strip()
    image_mode = (os.environ.get(f"LLM_IMAGE_MODE_{t}") or _LLM_IMAGE_MODE_DEFAULT).strip().lower()
    if image_mode not in _LLM_IMAGE_MODES:
        image_mode = _LLM_IMAGE_MODE_DEFAULT
    return {"provider": provider, "base_url": base_url, "model": model,
            "api_key": api_key, "image_mode": image_mode,
            "extra_body": get_llm_extra_body(tier),
            "structured_output": _llm_structured_output(tier),
            **_llm_anthropic_caps(tier, provider)}


# Structured-output capability of a tier's openai_compat endpoint (spec teach-compose-v2
# OQ-2, ADR-0092). ``none`` (default): the endpoint cannot be trusted with
# ``response_format`` (ollama answers 501) — the gateway strips it and recovers JSON from a
# forced tool call (TD-0310). ``json_schema``: the endpoint ENFORCES a JSON schema sent as
# ``response_format: {"type": "json_schema", ...}`` (guided decoding — verified on the H100
# vLLM 2026-10-23), so a caller that opts in gets schema-constrained output. Per tier,
# because one deploy can mix endpoints; ``response_format`` itself stays gateway-owned
# (``_EXTRA_BODY_RESERVED``) — this knob only says what the endpoint can do.
_LLM_STRUCTURED_OUTPUT_NONE = "none"
_LLM_STRUCTURED_OUTPUT_JSON_SCHEMA = "json_schema"
_LLM_STRUCTURED_OUTPUT_MODES = (_LLM_STRUCTURED_OUTPUT_NONE, _LLM_STRUCTURED_OUTPUT_JSON_SCHEMA)


def _llm_structured_output(tier: str) -> str:
    """``LLM_STRUCTURED_OUTPUT_<TIER>`` → ``none`` | ``json_schema`` (blank ⇒ ``none``).

    Fail-loud on any other value: a typo that silently meant ``none`` would leave a
    deploy believing its output is schema-enforced when it is not."""
    raw = (os.environ.get(f"LLM_STRUCTURED_OUTPUT_{tier.upper()}") or "").strip().lower()
    if not raw:
        return _LLM_STRUCTURED_OUTPUT_NONE
    if raw not in _LLM_STRUCTURED_OUTPUT_MODES:
        raise ValueError(
            f"LLM_STRUCTURED_OUTPUT_{tier.upper()} must be one of "
            f"{list(_LLM_STRUCTURED_OUTPUT_MODES)}, got {raw!r}")
    return raw


# Capabilities of a tier's ANTHROPIC model (first value = default = today's request; not a
# model list). TOOL_CHOICE (#2306, ADR-0084): ``auto`` for a model that 400s on forced tool use
# (claude-opus-5-5) — ``auto`` + a line naming the tool, recovery in ``llm_structured_fallback``.
# SAMPLING (#2358): ``none`` drops the caller's ``temperature`` (Claude 5.5 400s on it).
# EFFORT (#2358; blank ⇒ not sent) → ``output_config.effort`` (SDK ``OutputConfigParam``).
_LLM_TOOL_CHOICE_MODES = ("forced", "auto")
_LLM_SAMPLING_MODES = ("default", "none")
_LLM_EFFORT_MODES = ("", "low", "medium", "high", "xhigh", "max")


def _llm_anthropic_knob(tier: str, provider: str, knob: str, modes: tuple[str, ...]) -> str:
    """``LLM_<KNOB>_<TIER>`` → one of ``modes`` (blank ⇒ ``modes[0]``). Fail-loud on any other
    value, and on a non-default value for a non-anthropic tier (the knob would be dead)."""
    name = f"LLM_{knob}_{tier.upper()}"
    raw = (os.environ.get(name) or "").strip().lower() or modes[0]
    if raw not in modes:
        raise ValueError(f"{name} must be one of {list(modes)}, got {raw!r}")
    if raw != modes[0] and provider != _LLM_PROVIDER_ANTHROPIC:
        raise ValueError(f"{name}={raw} is anthropic-only; unset it for provider {provider}")
    return raw


def _llm_anthropic_caps(tier: str, provider: str) -> dict[str, str]:  # the knobs above
    return {k.lower(): _llm_anthropic_knob(tier, provider, k, m) for k, m in (
        ("TOOL_CHOICE", _LLM_TOOL_CHOICE_MODES), ("SAMPLING", _LLM_SAMPLING_MODES),
        ("EFFORT", _LLM_EFFORT_MODES))}


# Request fields the endpoint-specific knob may NOT override: they are owned by the
# gateway (prompt, streaming, usage accounting, tool contract). Anything else is
# passed through verbatim to the openai_compat endpoint.
_EXTRA_BODY_RESERVED = frozenset({
    "model", "messages", "stream", "stream_options", "max_tokens", "tools",
    "tool_choice", "response_format",
})


def get_llm_extra_body(tier: str) -> dict:
    """Endpoint-specific request fields for an openai_compat tier
    (``LLM_EXTRA_BODY_<TIER>``, a JSON object; ADR-0057).

    One knob instead of one env var per vendor flag, because the same intent is
    not standardised across servers. Turning thinking OFF for the KB composer is
    ``{"reasoning_effort": "none"}`` on both ollama (Context7 ``openai/openai.go``
    ``ThinkingFromReasoningEffort``) and vLLM (maps it to ``enable_thinking=false``;
    an explicit ``chat_template_kwargs`` would override it there). Fail-loud on a malformed value: a
    silently ignored "thinking off" would make every KB turn several times slower.
    Gateway-owned fields (:data:`_EXTRA_BODY_RESERVED`) are rejected, not merged."""
    import json as _json

    raw = (os.environ.get(f"LLM_EXTRA_BODY_{tier.upper()}") or "").strip()
    if not raw:
        return {}
    try:
        value = _json.loads(raw)
    except ValueError as exc:
        raise ValueError(f"LLM_EXTRA_BODY_{tier.upper()} is not valid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"LLM_EXTRA_BODY_{tier.upper()} must be a JSON object")
    clash = sorted(_EXTRA_BODY_RESERVED & set(value))
    if clash:
        raise ValueError(
            f"LLM_EXTRA_BODY_{tier.upper()} may not set gateway-owned field(s): {clash}")
    return value


# ── Decision tier enablement (ADR-0049; spec R-15/R-16, T-12) ────────────────
# The decision tier is the ONE tier that can be ABSENT: it needs a self-hosted
# logprobs-capable endpoint (GPU — spec OQ-12) and an approved license (OQ-13),
# neither of which exists yet. So it is OFF unless a deploy says otherwise, and
# every consumer must have a degrade path for "no decision model".
#
# ``LLM_DECISION_ENABLED`` is a SEPARATE switch from ``LLM_PROVIDER_DECISION`` on
# purpose: an operator can stage the endpoint config (provider/base_url/model) in
# the ConfigMap and turn the tier on in a second, reviewable step — and can turn
# it off again during an incident without deleting the routing config.

#: How many top alternatives the decision call asks for. 5 covers a closed label
#: set of up to 5 choices plus tokenizer noise ("YES"/" YES"/"Y"). Bounded by
#: :data:`_DECISION_TOP_LOGPROBS_MAX` because ollama rejects > 20
#: (``api/types.go``: "Valid values are 0-20") — Context7-verified 2026-10-09.
_DECISION_TOP_LOGPROBS_DEFAULT = 5
_DECISION_TOP_LOGPROBS_MAX = 20

_TRUTHY = ("1", "true", "yes", "on")


def get_decision_tier_config() -> dict[str, object]:
    """Resolve the decision tier: ``{enabled, provider, base_url, model, api_key,
    top_logprobs}``.

    ``enabled`` is ``True`` only when ``LLM_DECISION_ENABLED`` is one of
    ``1/true/yes/on`` — DEFAULT OFF, which puts every consumer in degrade mode
    (spec T-13: no GPU/license decision yet). The routing fields follow the same
    ``LLM_{PROVIDER,BASE_URL,MODEL,API_KEY}_DECISION`` env pattern as every other
    tier, so turning the tier on needs no code change.

    ``top_logprobs`` (``LLM_DECISION_TOP_LOGPROBS``) is clamped to 1..20: the
    ollama OpenAI-compat endpoint rejects a larger value outright, and vLLM only
    accepts a positive value or -1. Unparseable/out-of-range → the default.

    ``base_url`` does NOT inherit the shared localhost-ollama default: a decision
    tier switched on without its endpoint would otherwise point at a machine that
    almost never runs ollama, every call would fail as a transport error, and the
    evidence gate would degrade on EVERY turn while the operator believed the gate
    was live. Blank is returned instead, and the client fails loud on it."""
    raw_enabled = (os.environ.get("LLM_DECISION_ENABLED") or "").strip().lower()
    cfg = get_llm_tier_config("decision")
    raw_top = os.environ.get("LLM_DECISION_TOP_LOGPROBS")
    top_logprobs = _DECISION_TOP_LOGPROBS_DEFAULT
    if raw_top and raw_top.strip():
        try:
            parsed = int(raw_top.strip())
        except ValueError:
            parsed = 0
        if 1 <= parsed <= _DECISION_TOP_LOGPROBS_MAX:
            top_logprobs = parsed
    return {
        "enabled": raw_enabled in _TRUTHY,
        "provider": cfg["provider"],
        "base_url": (os.environ.get("LLM_BASE_URL_DECISION") or "").strip(),
        "model": cfg["model"],
        "api_key": cfg["api_key"],
        "top_logprobs": top_logprobs,
    }


# ── Image ingestion for multimodal scoring (Stage-4 vision) ──────────────────
# Config for extracting image urls from conversations and (best-effort) fetching
# them for inline base64 delivery. All read at CALL time. SECURITY: the fetch path
# is SSRF-guarded — only http(s) + an allowlisted host suffix, with a byte cap, so
# a conversation can never make the server fetch an arbitrary internal URL.

_IMAGE_HOST_ALLOWLIST_DEFAULT = ".fptcloud.com"  # public FRT S3 (s3-sgn10.fptcloud.com)
_IMAGE_MAX_BYTES_DEFAULT = 12 * 1024 * 1024  # 12 MiB — a chat photo is well under this
_IMAGE_FETCH_TIMEOUT_S_DEFAULT = 20.0


def get_scoring_max_images(default: int = 6) -> int:
    """Max images to extract per conversation (``AGENTOS_SCORING_MAX_IMAGES``). A
    non-positive / unparseable value falls back to the default (never 0/negative)."""
    raw = os.environ.get("AGENTOS_SCORING_MAX_IMAGES")
    if not raw:
        return default
    try:
        val = int(raw)
    except ValueError:
        return default
    return val if val > 0 else default


def get_scoring_vision_enabled(default: bool = True) -> bool:
    """Whether the scoring judge routes image-bearing conversations to the vision
    tier (``AGENTOS_SCORING_VISION_ENABLED``; default on). Any of ``1/true/yes/on``
    → True; ``0/false/no/off`` → False."""
    raw = os.environ.get("AGENTOS_SCORING_VISION_ENABLED")
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def get_image_max_bytes(default: int = _IMAGE_MAX_BYTES_DEFAULT) -> int:
    """Byte cap for a fetched image (``AGENTOS_IMAGE_MAX_BYTES``); an oversize
    image is skipped (best-effort). Non-positive/unparseable → default."""
    raw = os.environ.get("AGENTOS_IMAGE_MAX_BYTES")
    if not raw:
        return default
    try:
        val = int(raw)
    except ValueError:
        return default
    return val if val > 0 else default


def get_image_fetch_timeout_s(default: float = _IMAGE_FETCH_TIMEOUT_S_DEFAULT) -> float:
    """Per-image fetch timeout in seconds (``AGENTOS_IMAGE_FETCH_TIMEOUT_S``).
    Non-positive/unparseable → default."""
    raw = os.environ.get("AGENTOS_IMAGE_FETCH_TIMEOUT_S")
    if not raw:
        return default
    try:
        val = float(raw)
    except ValueError:
        return default
    return val if val > 0 else default


def get_image_host_allowlist() -> list[str]:
    """Allowed image-host SUFFIXES (``AGENTOS_IMAGE_HOST_ALLOWLIST``, comma-sep).

    SSRF guard: the image fetcher only downloads a url whose host ENDS WITH one of
    these suffixes. Default is the public FRT S3 domain (``.fptcloud.com``) so an
    untrusted conversation cannot point the server at an internal host. Lower-cased,
    stripped, non-empty entries only; an empty/unset env var uses the default."""
    raw = os.environ.get("AGENTOS_IMAGE_HOST_ALLOWLIST")
    if not raw or not raw.strip():
        return [_IMAGE_HOST_ALLOWLIST_DEFAULT]
    out = [h.strip().lower() for h in raw.split(",") if h.strip()]
    return out or [_IMAGE_HOST_ALLOWLIST_DEFAULT]


def get_llm_model(tier: str) -> str:
    """Resolve the concrete model id for an LLM routing ``tier`` — the ``model`` of
    :func:`get_llm_tier_config` (back-compat shim; provider/base_url also available)."""
    return get_llm_tier_config(tier)["model"]


# ── Self-hosted classification (factory GOV2, rules §4.1 / ADR-0057) ─────────
# THE one answer to "does a call on this tier stay inside the company?". A tier is
# self-hosted only when its provider is ``openai_compat`` (Anthropic is always an outside
# provider) AND its endpoint host is internal by the platform's own rule, decided from
# config alone (no DNS lookup — deterministic, no network):
#   * an IP literal that is loopback or private (RFC 1918 / ULA; link-local is NOT — it is
#     the cloud metadata range, never an LLM);
#   * ``localhost``, a single-label name (a k8s short Service name), or a name ending in
#     ``.svc`` / ``.cluster.local`` / ``.localhost`` (in-cluster Services) or ``.test``
#     (RFC 6761 reserved, never on the public internet — local kind / test doubles);
#   * a host listed in ``LLM_SELF_HOSTED_HOSTS`` (comma-separated; an entry starting with
#     ``.`` matches that suffix) — for a company endpoint with a public-looking DNS name.
# Anything else (e.g. a marketplace / SaaS ``https://…`` host) is EXTERNAL. An explicit-only
# tier (``faq``) whose env is incomplete is not self-hosted (never assumed). Consumers:
# the data-class LLM guard (``runtime.ai.llm_data_class_guard``) and the workflow OCR gate.
_INTERNAL_HOST_SUFFIXES = (".svc", ".cluster.local", ".localhost", ".test")


def _self_hosted_hosts() -> tuple[str, ...]:
    raw = os.environ.get("LLM_SELF_HOSTED_HOSTS") or ""
    return tuple(h.strip().lower() for h in raw.split(",") if h.strip())


def endpoint_is_internal(base_url: str) -> bool:
    """``True`` when ``base_url``'s host is internal by the rule above."""
    import ipaddress
    from urllib.parse import urlsplit

    try:
        host = (urlsplit((base_url or "").strip()).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    if not host:
        return False
    for entry in _self_hosted_hosts():
        if host == entry.lstrip(".") or (entry.startswith(".") and host.endswith(entry)):
            return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return (host == "localhost" or "." not in host
                or host.endswith(_INTERNAL_HOST_SUFFIXES))
    mapped = getattr(ip, "ipv4_mapped", None)
    ip = mapped or ip
    return bool(ip.is_loopback or (ip.is_private and not ip.is_link_local))


def tier_is_self_hosted(tier: str) -> bool:
    """``True`` only when a call on ``tier`` is served by a company-internal endpoint
    (``openai_compat`` + :func:`endpoint_is_internal`). Read at CALL time."""
    try:
        cfg = get_llm_tier_config(tier)
    except LLMTierNotConfiguredError:
        return False
    return (cfg.get("provider") == _LLM_PROVIDER_OPENAI_COMPAT
            and endpoint_is_internal(str(cfg.get("base_url") or "")))
