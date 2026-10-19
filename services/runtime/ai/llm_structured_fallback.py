"""TD-0310 — recover structured output from forced-tool calls on openai_compat.

ollama's forced ``tool_choice`` is best-effort: a large/nested schema frequently
comes back as an EMPTY assistant turn (no ``tool_calls``), so
``LLMService.complete_with_tool`` sees ``tool_input=None`` and the feature
silently degrades (``analyze_requirement`` ~80 % empty, ``extract_intake`` /
``generate_skill_specs`` 0/3 — see docs/roadmap/decisions/0057). Rather than
route to Anthropic (ADR-0057 keeps everything self-hosted), recover
DETERMINISTICALLY in two stages, measured per feature:

  1. ``content_json`` — the model emitted the JSON object as prose / fenced text
     in ``message.content`` instead of a tool call; parse it out.
  2. ``retry`` — one more completion WITHOUT tools, the tool's JSON schema
     appended to the prompt asking for a single JSON object only; parse that.

A terminal miss increments ``stage=failed`` and the caller keeps ``None`` — i.e.
the recovery can only make a forced-tool call BETTER, never worse than the
pre-TD-0310 behaviour (graceful degradation preserved).

Extracted from ``llm_service`` so that file stays within the 500-LOC guardrail;
the JSON extractor is reused by ``scoring.evaluate`` (one tolerant parser, DRY).
"""
from __future__ import annotations

import json
import re
from typing import Any

_FENCE_OPEN_RE = re.compile(r"^```[a-zA-Z0-9_]*\s*")
_FENCE_CLOSE_RE = re.compile(r"\s*```$")


def extract_json_object(text: str) -> dict[str, Any] | None:
    """Best-effort parse of ONE JSON object out of ``text``.

    Tolerates a ```` ```json ```` fence and arbitrary prose around the object
    (``Sure! {…} done``). Returns the parsed dict, or ``None`` when no JSON object
    can be recovered. This is the shared tolerant parser the LLM gateway and the
    QA-scoring judge both rely on now that ``response_format`` is dropped on
    openai_compat (ollama returns HTTP 501 for it)."""
    if not text or not text.strip():
        return None
    s = text.strip()
    if s.startswith("```"):
        s = _FENCE_CLOSE_RE.sub("", _FENCE_OPEN_RE.sub("", s)).strip()
    try:
        obj = json.loads(s)
        if isinstance(obj, dict):
            return obj
    except (json.JSONDecodeError, ValueError):
        pass
    # Fall back to the widest {...} span.
    i, j = s.find("{"), s.rfind("}")
    if i != -1 and j != -1 and j > i:
        try:
            obj = json.loads(s[i : j + 1])
            if isinstance(obj, dict):
                return obj
        except (json.JSONDecodeError, ValueError):
            pass
    return None


def extract_tool_input(raw: Any) -> dict[str, Any] | None:
    """Pull the forced-tool arguments out of a raw provider response.

    Handles BOTH gateway providers: anthropic (SDK message with ``content``
    blocks where ``type == 'tool_use'``) and openai_compat (the httpx helper
    stashes a parsed dict under ``raw['tool_input']``). Returns the dict or
    ``None``."""
    if isinstance(raw, dict):
        ti = raw.get("tool_input")
        return ti if isinstance(ti, dict) else None
    if raw:
        for block in getattr(raw, "content", None) or []:
            if getattr(block, "type", None) == "tool_use":
                ti = getattr(block, "input", None)
                return ti if isinstance(ti, dict) else None
    return None


def _bump(stage: str, feature: str) -> None:
    """Count one recovery stage. Best-effort: a metrics error must NEVER break an
    LLM call (prometheus_client may be absent in a minimal env)."""
    try:
        from .metrics import STRUCTURED_OUTPUT_FALLBACK
        STRUCTURED_OUTPUT_FALLBACK.labels(feature=feature, stage=stage).inc()
    except Exception:  # noqa: BLE001 — observability is best-effort, never fatal
        pass


def _schema_prompt_suffix(tools: list[dict] | None) -> str:
    """A 'JSON only' instruction with the tool's ``input_schema`` appended, so the
    retry asks for exactly the shape the forced tool wanted — without a tool call
    (which is the thing ollama drops)."""
    schema: Any = {}
    if tools:
        first = tools[0] or {}
        schema = first.get("input_schema") or first.get("parameters") or {}
    return (
        "\n\nRespond with a SINGLE valid JSON object and NOTHING else — no prose, "
        "no markdown fence, no tool call. The object MUST conform to this JSON "
        "schema:\n" + json.dumps(schema, ensure_ascii=False)
    )


def recover_tool_input(
    svc: Any,
    *,
    feature: str,
    system_prompt: str,
    user_prompt: str,
    tools: list[dict] | None,
    model_tier: str,
    cache_static: bool,
    metadata: dict | None,
    max_tokens: int,
    first_text: str,
) -> dict[str, Any] | None:
    """Two-stage recovery when a forced-tool call returned no ``tool_input``.

    Call ONLY for the openai_compat provider (anthropic always emits the tool).
    Returns the recovered dict, or ``None`` (caller keeps ``None`` — never worse
    than before). ``svc`` is the :class:`LLMService` (passed in to avoid an import
    cycle); the retry goes back through its audited ``complete`` so the extra call
    is still measured + redacted like any other."""
    from .llm_errors import BreakerOpenError, LLMUnavailableError

    # Stage 1 — the JSON is already sitting in the message content.
    obj = extract_json_object(first_text)
    if obj:
        _bump("content_json", feature)
        return obj

    # Stage 2 — one retry WITHOUT tools, the schema inlined, asking for JSON only.
    try:
        resp = svc.complete(
            feature=feature,
            system_prompt=system_prompt,
            user_prompt=user_prompt + _schema_prompt_suffix(tools),
            model_tier=model_tier,
            cache_static=cache_static,
            metadata=metadata,
            max_tokens=max_tokens,
            temperature=0,
        )
    except (LLMUnavailableError, BreakerOpenError):
        # The recovery is best-effort; a failed retry must degrade to the SAME
        # None the caller got pre-TD-0310, not raise a new error at it.
        _bump("failed", feature)
        return None
    obj = extract_json_object(resp.text)
    if obj:
        _bump("retry", feature)
        return obj
    _bump("failed", feature)
    return None


__all__ = [
    "extract_json_object",
    "extract_tool_input",
    "recover_tool_input",
]
