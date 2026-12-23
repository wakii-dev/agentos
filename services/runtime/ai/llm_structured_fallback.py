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

ADR-0092 (spec teach-compose-v2 OQ-2): a tier whose endpoint ENFORCES a JSON schema
(``LLM_STRUCTURED_OUTPUT_<TIER>=json_schema``, e.g. vLLM guided decoding) serves a caller
that opts in (``complete_with_tool(json_schema_output=True)``) with ``response_format:
json_schema`` instead of the forced tool — :func:`complete_json_schema`. The answer is
still parsed by the tolerant parser and VALIDATED against the schema that was sent; a
mismatch is counted and dropped (fail-loud, never passed on as valid). Tiers without the
capability keep the TD-0310 path byte-for-byte.
"""
from __future__ import annotations

import dataclasses
import json
import logging
import re
from typing import Any

from jsonschema import Draft202012Validator

from .llm_anthropic_tools import TOOL_CHOICE_AUTO

logger = logging.getLogger(__name__)

#: ``mode`` label values of ``agentos_llm_structured_output_total`` (metrics.STRUCTURED_OUTPUT).
MODE_JSON_SCHEMA = "json_schema"
MODE_TOOL = "tool"
_OPENAI_COMPAT = "openai_compat"
#: OpenAI ``json_schema.name`` alphabet / length (``^[a-zA-Z0-9_-]{1,64}$``).
_SCHEMA_NAME_RE = re.compile(r"[^A-Za-z0-9_-]")
_MAX_LOGGED_PROBLEMS = 5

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


def _record(feature: str, mode: str, outcome: str) -> None:
    """Count one structured output by request mode + outcome (best-effort, like _bump)."""
    try:
        from .metrics import STRUCTURED_OUTPUT
        STRUCTURED_OUTPUT.labels(feature=feature, mode=mode, outcome=outcome).inc()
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
    temperature: float | None = 0,
    images: list[str] | None = None,
) -> dict[str, Any] | None:
    """Two-stage recovery when a forced-tool call returned no ``tool_input``.

    Called for openai_compat, and for an anthropic ``auto`` tier (#2306) that did not
    call the tool. ``temperature`` of the retry: 0 on openai_compat (TD-0310); the caller's
    own value on anthropic (a model may refuse sampling params). Returns the recovered dict, or ``None`` (caller keeps ``None`` — never worse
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
    # An image read retries WITH its image (the answer is about the image).
    try:
        resp = svc.complete(
            feature=feature,
            system_prompt=system_prompt,
            user_prompt=user_prompt + _schema_prompt_suffix(tools),
            model_tier=model_tier,
            cache_static=cache_static,
            metadata=metadata,
            max_tokens=max_tokens,
            temperature=temperature,
            **({"images": images} if images else {}),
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


def tool_path_input(svc: Any, resp: Any, *, temperature: float | None = None,
                    **call: Any) -> dict[str, Any] | None:
    """``tool_input`` of a forced-tool response: the tool call itself, else the TD-0310
    recovery (openai_compat, and an anthropic ``auto`` tier — :func:`_anthropic_auto_input`).
    ``call`` = the original call's ``feature, system_prompt, user_prompt, tools, model_tier,
    cache_static, metadata, max_tokens``; ``temperature`` = the caller's. Counted as
    ``mode=tool`` so it compares with ``mode=json_schema`` (ADR-0092)."""
    tool_input = extract_tool_input(resp.raw_response)
    if resp.provider != _OPENAI_COMPAT:
        if getattr(resp, "tool_mode", "") != TOOL_CHOICE_AUTO:
            return tool_input  # a forced anthropic tier always emits the tool (unchanged)
        if tool_input:
            _record(call["feature"], MODE_TOOL, "ok")
            return tool_input  # ``{}`` on an auto tier (no strict) counts as no call
        return _anthropic_auto_input(svc, resp, temperature=temperature, **call)
    if tool_input:
        _record(call["feature"], MODE_TOOL, "ok")
        return tool_input
    tool_input = recover_tool_input(svc, first_text=resp.text, **call)
    _record(call["feature"], MODE_TOOL, "recovered" if tool_input else "failed")
    return tool_input


#: Anthropic ``stop_reason`` values a retry with the same budget/prompt cannot fix.
_FINAL_STOPS = {"refusal": "refusal", "max_tokens": "truncated",
                "model_context_window_exceeded": "truncated"}


def _anthropic_auto_input(svc: Any, resp: Any, *, temperature: float | None,
                          **call: Any) -> dict[str, Any] | None:
    """An ``auto`` anthropic tier (#2306) replied without the tool (or with ``{}``):
    refusal / ``max_tokens`` / a full context window raise at once (a retry with the same prompt and budget cannot
    fix them); otherwise the shared recovery; a terminal miss raises — never a silent
    empty result."""
    from .llm_errors import StructuredOutputMissingError

    feature = call["feature"]
    stop = str(getattr(resp.raw_response, "stop_reason", "") or "")
    if stop in _FINAL_STOPS:
        _record(feature, MODE_TOOL, _FINAL_STOPS[stop])
        raise StructuredOutputMissingError(
            f"{feature}: {resp.model} returned no tool call (stop_reason={stop})")
    tool_input = recover_tool_input(svc, first_text=resp.text, temperature=temperature, **call)
    _record(feature, MODE_TOOL, "recovered" if tool_input else "failed")
    if tool_input is None:
        raise StructuredOutputMissingError(
            f"{feature}: {resp.model} returned no tool call and no JSON (stop_reason={stop})")
    return tool_input


def json_schema_response_format(name: str, schema: dict[str, Any]) -> dict[str, Any]:
    """The ``response_format`` for an endpoint-enforced schema: the grammar-safe copy of
    ``schema`` (``llm_openai_compat._grammar_schema`` — a recursive schema keeps its local
    ``$defs`` so nested occurrences stay constrained; any other is inlined like a tool's
    ``parameters``), ``strict``, under a name in the OpenAI alphabet."""
    from .llm_openai_compat import _grammar_schema

    safe = _SCHEMA_NAME_RE.sub("_", name or "")[:64] or "structured_output"
    return {"type": "json_schema",
            "json_schema": {"name": safe, "strict": True, "schema": _grammar_schema(schema)}}


def wire_response_format(tier_cfg: dict, response_format: dict | None) -> dict | None:
    """What the openai_compat path may send as ``response_format``: a ``json_schema``
    format, and only to a tier whose endpoint declares that capability. Anything else is
    stripped (ollama answers ``response_format`` with HTTP 501 — TD-0310)."""
    if (response_format and response_format.get("type") == MODE_JSON_SCHEMA
            and tier_cfg.get("structured_output") == MODE_JSON_SCHEMA):
        return response_format
    return None


def _finish_reason(raw: Any) -> str:
    choices = ((raw or {}).get("raw") or {}).get("choices") if isinstance(raw, dict) else None
    return str((choices or [{}])[0].get("finish_reason") or "") if choices else ""


def complete_json_schema(
    svc: Any, *, feature: str, system_prompt: str, user_prompt: str,
    tools: list[dict[str, Any]], model_tier: str, cache_static: bool,
    metadata: dict | None, max_tokens: int, temperature: float | None,
    images: list[str] | None = None,
) -> Any:
    """Serve a forced single-tool call as ``response_format: json_schema`` (ADR-0092).

    Returns ``None`` — the caller takes the unchanged tool path — unless the call's tier
    is openai_compat with ``structured_output=json_schema`` and exactly one tool is
    offered. Otherwise returns the ``LLMResponse`` with ``tool_input`` = the answer when
    it parses AND validates against the schema that was sent; ``None`` otherwise
    (counted ``unparseable`` | ``truncated`` | ``schema_mismatch`` and logged with the
    problem locations, never the content). The schema is ALSO shown in the prompt: the
    grammar only constrains, it does not tell the model the shape — probed on the H100
    vLLM 2026-10-23, a Rule IR answer without it runs into a required key the model did
    not plan for and pads whitespace until ``max_tokens`` (fixture
    ``llm_json_schema_recorded/vllm_json_schema_answers.json``)."""
    from .llm_openai_compat import _wire_schema
    from .llm_service import _LLM_PROVIDER_OPENAI_COMPAT, _resolve_tier_config

    if not tools or len(tools) != 1:
        return None
    tenant = (metadata or {}).get("tenant_id", "__default__")
    _tier, cfg = _resolve_tier_config(feature, model_tier, tenant)
    if (cfg.get("provider") != _LLM_PROVIDER_OPENAI_COMPAT
            or cfg.get("structured_output") != MODE_JSON_SCHEMA):
        return None
    tool = tools[0] or {}
    schema = tool.get("input_schema") or tool.get("parameters") or {}
    fmt = json_schema_response_format(str(tool.get("name") or ""), schema)
    wire = fmt["json_schema"]["schema"]  # the grammar; validated against below
    # The prompt shows the inlined (``$ref``-free) copy: the model reads it (rc1).
    resp = svc.complete(
        feature=feature, system_prompt=system_prompt,
        user_prompt=user_prompt + _schema_prompt_suffix([{"input_schema": _wire_schema(schema)}]),
        model_tier=model_tier, cache_static=cache_static, metadata=metadata,
        max_tokens=max_tokens, temperature=temperature, response_format=fmt,
        **({"images": images} if images else {}))
    obj = extract_json_object(resp.text)
    problems: list[str] = []
    if obj is None:
        outcome = "truncated" if _finish_reason(resp.raw_response) == "length" else "unparseable"
    else:
        problems = sorted({"/".join(map(str, e.absolute_path)) or "(root)"
                           for e in Draft202012Validator(wire).iter_errors(obj)})
        outcome = "schema_mismatch" if problems else "ok"
    _record(feature, MODE_JSON_SCHEMA, outcome)
    if outcome != "ok":
        logger.warning("structured output %s on %s (json_schema mode): %s", outcome, feature,
                       problems[:_MAX_LOGGED_PROBLEMS])
        obj = None
    return dataclasses.replace(resp, tool_input=obj)


__all__ = [
    "complete_json_schema",
    "extract_json_object",
    "extract_tool_input",
    "json_schema_response_format",
    "recover_tool_input",
    "tool_path_input",
    "wire_response_format",
]
