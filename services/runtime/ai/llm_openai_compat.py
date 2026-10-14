"""OpenAI-compatible chat-completions provider (ollama + vLLM) via httpx.

Used by :class:`LLMService` when a tier's provider (config_infra
``get_llm_tier_config``) is ``openai_compat``. The wire shape is the OpenAI
``POST {base_url}/chat/completions`` contract, so ONE path serves BOTH local
ollama (``http://localhost:11434/v1``) and a deployed vLLM server — the model is
chosen purely by config.

Context7-verified (2026-07-01):
  * ollama OpenAI-compat: ``POST /v1/chat/completions`` body ``{model, messages,
    response_format, temperature, max_tokens, stream}`` → ``choices[0].message.content``
    + ``usage.{prompt,completion}_tokens`` (ollama/ollama openai-compatibility.mdx).
  * httpx 0.28.x: ``httpx.Client(timeout=httpx.Timeout(...))`` + ``.post(url, json=,
    headers=)`` + ``.raise_for_status()`` + ``.json()`` (encode/httpx).

Structured JSON output is requested via ``response_format`` (``{"type":"json_object"}``);
ollama and vLLM both honour it. Token usage is mapped from the OpenAI-style
``prompt_tokens``/``completion_tokens`` to the gateway-internal
``input_tokens``/``output_tokens`` so cost/audit stay uniform across providers.
"""
from __future__ import annotations

import json
from typing import Any

import httpx

# Generous read timeout: a 30B local model on CPU/modest-GPU can take tens of
# seconds for a long structured-JSON judgement. Bounded (never None) so a wedged
# endpoint fails loud instead of hanging forever.
DEFAULT_TIMEOUT = httpx.Timeout(connect=5.0, read=180.0, write=30.0, pool=30.0)


#: JSON-Schema keywords a grammar-constrained server cannot compile. Probed
#: 2026-10-13 against vLLM behind the FPT Cloud marketplace (36 keywords, one forced
#: tool each): these four fail the WHOLE request ("Grammar error: Unimplemented keys"
#: → 400, ``minProperties`` → 500); every other keyword in use compiled. They are
#: stripped from the WIRE copy only — the in-app deterministic validators
#: (``validate_intake`` …) still check the caller's full schema, so the guarantee
#: moves from "grammar" to "Validation", never silently disappears.
_GRAMMAR_UNSUPPORTED_KEYWORDS = frozenset({
    "uniqueItems", "contains", "propertyNames", "minProperties",
})
#: Keys whose value is a ``{name: subschema}`` map (the names are DATA, not keywords).
_SCHEMA_MAP_KEYS = frozenset({
    "properties", "patternProperties", "$defs", "definitions", "dependentSchemas",
})


def _wire_schema(node: Any) -> Any:
    """Copy of a JSON schema without :data:`_GRAMMAR_UNSUPPORTED_KEYWORDS`.

    Schema-position aware: a property literally named ``contains`` under
    ``properties`` is kept; only keyword positions are stripped."""
    if isinstance(node, list):
        return [_wire_schema(x) for x in node]
    if not isinstance(node, dict):
        return node
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key in _GRAMMAR_UNSUPPORTED_KEYWORDS:
            continue
        if key in _SCHEMA_MAP_KEYS and isinstance(value, dict):
            out[key] = {name: _wire_schema(sub) for name, sub in value.items()}
        else:
            out[key] = _wire_schema(value)
    return out


def anthropic_tools_to_openai(tools: list[dict] | None) -> list[dict] | None:
    """Translate the anthropic tool shape (``{name, description, input_schema}``)
    to the OpenAI function-tool shape. Returns ``None`` for an empty/absent list so
    the caller omits the ``tools`` field entirely. The ``parameters`` schema is the
    grammar-safe wire copy (:func:`_wire_schema`)."""
    if not tools:
        return None
    out: list[dict] = []
    for t in tools:
        out.append({
            "type": "function",
            "function": {
                "name": t.get("name", ""),
                "description": t.get("description", ""),
                "parameters": _wire_schema(
                    t.get("input_schema") or t.get("parameters") or {"type": "object"}),
            },
        })
    return out


#: Anthropic ``tool_choice.type`` → OpenAI string mode (the named form is handled
#: separately). OpenAI accepts ``"none" | "auto" | "required"`` or
#: ``{"type":"function","function":{"name":…}}`` (vLLM "Named Function Calling").
_ANTHROPIC_TOOL_CHOICE_MODE = {"auto": "auto", "any": "required", "none": "none"}


def anthropic_tool_choice_to_openai(tool_choice: Any) -> Any:
    """Translate the gateway's anthropic-shaped ``tool_choice`` to the OpenAI shape.

    Callers build ``{"type": "tool", "name": X}`` (anthropic). Sent verbatim to an
    OpenAI-compatible server it is a schema violation: ollama silently ignores it
    (so the force was never applied), a strict server (vLLM behind FPT Cloud
    marketplace) rejects the whole request with HTTP 400. Already-OpenAI values pass
    through unchanged; anything else fails loud instead of reaching the wire."""
    if tool_choice is None or isinstance(tool_choice, str):
        return tool_choice
    if not isinstance(tool_choice, dict):
        raise ValueError(f"unsupported tool_choice: {tool_choice!r}")
    kind = tool_choice.get("type")
    if kind == "function":
        return tool_choice
    if kind == "tool" and tool_choice.get("name"):
        return {"type": "function", "function": {"name": tool_choice["name"]}}
    if kind in _ANTHROPIC_TOOL_CHOICE_MODE:
        return _ANTHROPIC_TOOL_CHOICE_MODE[kind]
    raise ValueError(f"unsupported tool_choice: {tool_choice!r}")


def build_messages(system_prompt: str, user_prompt: str,
                   history: list[dict[str, Any]] | None,
                   user_content: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Assemble the OpenAI ``messages`` array: a leading ``system`` message (when
    given), the prior ``history`` verbatim, then the dynamic ``user`` prompt.

    When ``user_content`` is given (a multimodal parts array — text + image_url
    parts, Stage-4 vision) it becomes the user message ``content`` verbatim;
    otherwise the plain ``user_prompt`` string is used (text path UNCHANGED)."""
    messages: list[dict[str, Any]] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.extend(history or [])
    messages.append({"role": "user", "content": user_content if user_content is not None else user_prompt})
    return messages


def invoke_openai_compat(
    *,
    base_url: str,
    model: str,
    api_key: str | None = None,
    system_prompt: str,
    user_prompt: str,
    history: list[dict[str, Any]] | None = None,
    max_tokens: int = 4096,
    response_format: dict | None = None,
    tools: list[dict] | None = None,
    tool_choice: Any = None,
    temperature: float | None = None,
    timeout: httpx.Timeout | float | None = None,
    images: list[str] | None = None,
    image_mode: str = "auto",
    extra_body: dict[str, Any] | None = None,
) -> tuple[str, dict[str, int], dict[str, Any]]:
    """Call an OpenAI-compatible ``/chat/completions`` endpoint synchronously.

    When ``images`` is given (Stage-4 vision) the user message is built as a
    multimodal ``content`` array ``[{type:text},{type:image_url,...}]`` per
    ``image_mode`` (inline base64 for local ollama / url passthrough for a remote
    VL server). ``images=None`` → the plain text path, UNCHANGED.

    Returns ``(text, usage, raw)`` where ``usage`` uses the gateway-internal keys
    (``input_tokens``/``output_tokens``/``cache_read``/``cache_creation``) and
    ``raw`` carries the parsed JSON plus a best-effort parsed ``tool_input`` (for
    ``complete_with_tool``). Raises ``httpx.HTTPStatusError`` on a non-2xx response
    (its ``.response.status_code`` drives the gateway's retry classification) and
    ``httpx.RequestError`` on a transport failure (non-retryable → unavailable)."""
    if not base_url:
        raise ValueError("openai_compat provider requires a base_url")
    url = base_url.rstrip("/") + "/chat/completions"
    user_content: list[dict[str, Any]] | None = None
    if images:
        from .image_fetch import build_openai_image_parts

        image_parts = build_openai_image_parts(images, image_mode=image_mode, base_url=base_url)
        # Only switch to the multimodal content shape if at least one image survived
        # the fetch/guard; otherwise fall back to the plain text path (unchanged).
        if image_parts:
            user_content = [{"type": "text", "text": user_prompt}, *image_parts]
    payload: dict[str, Any] = {
        **(extra_body or {}),  # endpoint-specific (ADR-0057); gateway keys below win
        "model": model,
        "messages": build_messages(system_prompt, user_prompt, history, user_content),
        "max_tokens": max_tokens,
        "stream": False,
    }
    if temperature is not None:
        payload["temperature"] = temperature
    if response_format:
        payload["response_format"] = response_format
    oai_tools = anthropic_tools_to_openai(tools)
    if oai_tools:
        payload["tools"] = oai_tools
        if tool_choice:
            payload["tool_choice"] = anthropic_tool_choice_to_openai(tool_choice)

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    with httpx.Client(timeout=timeout or DEFAULT_TIMEOUT) as client:
        resp = client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    text = ""
    tool_input: dict[str, Any] | None = None
    choices = data.get("choices") or []
    if choices:
        msg = choices[0].get("message") or {}
        text = msg.get("content") or ""
        tool_calls = msg.get("tool_calls") or []
        if tool_calls:
            args = (tool_calls[0].get("function") or {}).get("arguments")
            if isinstance(args, str):
                try:
                    tool_input = json.loads(args)
                except (json.JSONDecodeError, ValueError):
                    tool_input = None
            elif isinstance(args, dict):
                tool_input = args

    u = data.get("usage") or {}
    usage = {
        "input_tokens": int(u.get("prompt_tokens", 0) or 0),
        "output_tokens": int(u.get("completion_tokens", 0) or 0),
        "cache_read": 0,
        "cache_creation": 0,
    }
    return text, usage, {"raw": data, "tool_input": tool_input}


__all__ = ["invoke_openai_compat", "anthropic_tool_choice_to_openai",
           "anthropic_tools_to_openai", "build_messages", "DEFAULT_TIMEOUT"]
