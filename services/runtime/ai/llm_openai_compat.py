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

from .llm_thinking_markers import strip_thinking_markers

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


#: A local reference into the schema's own ``$defs`` (the only form callers build).
_LOCAL_DEF_REF = "#/$defs/"


def _inline_refs(node: Any, defs: dict[str, Any], stack: tuple[str, ...] = ()) -> Any:
    """Copy of ``node`` with every ``#/$defs/<name>`` reference replaced by the definition.

    Probed 2026-10-23 on the kind vLLM endpoint (spec teach-compose-v2 Stage 3 rc1): a tool
    whose ``parameters`` reach their fields only through ``$ref`` is answered as if the
    fields did not exist (the model guesses names from the prose) — the same request with
    the references inlined is answered in shape. A definition that refers back to itself
    (a recursive grammar such as Rule IR expressions) is expanded once; the nested
    occurrence becomes a described placeholder. The caller's deterministic validator
    still checks its full schema, so nothing is silently dropped (rules §0 Validation)."""
    if isinstance(node, list):
        return [_inline_refs(x, defs, stack) for x in node]
    if not isinstance(node, dict):
        return node
    ref = node.get("$ref")
    name = ref[len(_LOCAL_DEF_REF):] if isinstance(ref, str) and ref.startswith(
        _LOCAL_DEF_REF) else None
    rest = {k: _inline_refs(v, defs, stack) for k, v in node.items()
            if k != "$defs" and not (name in defs and k == "$ref")}
    if name not in defs:
        return rest
    if name in stack:
        return {"description": f"nested {name}: same shape as the enclosing {name}", **rest}
    body = _inline_refs(defs[name], defs, (*stack, name))
    return {**body, **rest} if isinstance(body, dict) else body


def _strip_keywords(node: Any) -> Any:
    """Copy of a JSON schema without :data:`_GRAMMAR_UNSUPPORTED_KEYWORDS`.

    Schema-position aware: a property literally named ``contains`` under
    ``properties`` is kept; only keyword positions are stripped."""
    if isinstance(node, list):
        return [_strip_keywords(x) for x in node]
    if not isinstance(node, dict):
        return node
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key in _GRAMMAR_UNSUPPORTED_KEYWORDS:
            continue
        if key in _SCHEMA_MAP_KEYS and isinstance(value, dict):
            out[key] = {name: _strip_keywords(sub) for name, sub in value.items()}
        else:
            out[key] = _strip_keywords(value)
    return out


def _wire_schema(schema: Any) -> Any:
    """A self-contained copy of a tool schema (local ``$ref`` inlined, ``$defs`` dropped)
    without grammar-unsupported keywords — what an opt-in caller's model READS (rc1)."""
    defs = schema.get("$defs") if isinstance(schema, dict) else None
    if isinstance(defs, dict) and defs:
        schema = _inline_refs(schema, defs)
    return _strip_keywords(schema)


def inline_tool_refs(tools: list[dict] | None) -> list[dict] | None:
    """Copy of anthropic-shaped ``tools`` whose ``input_schema`` has local ``$ref`` inlined.

    Opt-in only (ADR-0092 callers, ``complete_with_tool(json_schema_output=True)``): the
    default tool path keeps the caller's ``$defs``/``$ref`` on the wire unchanged, so a
    schema of any other feature (e.g. an MCP tool's) reaches the endpoint as before."""
    if not tools:
        return tools
    out: list[dict] = []
    for t in tools:
        schema = t.get("input_schema") or t.get("parameters")
        defs = schema.get("$defs") if isinstance(schema, dict) else None
        if isinstance(defs, dict) and defs:
            t = {**{k: v for k, v in t.items() if k != "parameters"},
                 "input_schema": _inline_refs(schema, defs)}
        out.append(t)
    return out


def _local_refs(node: Any) -> set[str]:
    """Names of the ``#/$defs/<name>`` references anywhere under ``node``."""
    if isinstance(node, list):
        return set().union(*(_local_refs(x) for x in node)) if node else set()
    if not isinstance(node, dict):
        return set()
    ref = node.get("$ref")
    own = {ref[len(_LOCAL_DEF_REF):]} if isinstance(ref, str) and ref.startswith(
        _LOCAL_DEF_REF) else set()
    return own.union(*(_local_refs(v) for v in node.values()))


def _has_recursive_def(defs: dict[str, Any]) -> bool:
    """True when some definition reaches itself through local references (a cycle)."""
    edges = {name: _local_refs(body) & defs.keys() for name, body in defs.items()}
    for start in edges:
        seen: set[str] = set()
        todo = list(edges[start])
        while todo:
            name = todo.pop()
            if name == start:
                return True
            if name not in seen:
                seen.add(name)
                todo.extend(edges[name])
    return False


def _grammar_schema(schema: Any) -> Any:
    """The copy of a schema sent as the ``response_format`` GRAMMAR (json_schema mode).

    A recursive schema keeps its local ``$defs`` (keyword-stripped, not inlined): the
    inliner cuts a recursion after one level, so every nested occurrence (Rule IR
    ``derive/expr/args/0``, ``drop_rows/not/cmp`` …) would be left unconstrained and the
    caller's validator would reject what the grammar let through. vLLM's xgrammar compiles
    local ``$ref``/``$defs`` incl. recursion (Context7 vLLM stable: not among
    ``has_xgrammar_unsupported_json_features``; probed on the H100 endpoint 2026-10-23,
    spec teach-compose-v2 xi). A non-recursive schema is inlined as before — same
    constraint, wire unchanged. An opt-in caller's tool-path fallback is inlined too
    (:func:`inline_tool_refs`): there the model READS the parameters (rc1)."""
    defs = schema.get("$defs") if isinstance(schema, dict) else None
    if isinstance(defs, dict) and defs and _has_recursive_def(defs):
        return _strip_keywords(schema)
    return _wire_schema(schema)


def anthropic_tools_to_openai(tools: list[dict] | None) -> list[dict] | None:
    """Translate the anthropic tool shape (``{name, description, input_schema}``)
    to the OpenAI function-tool shape. Returns ``None`` for an empty/absent list so
    the caller omits the ``tools`` field entirely. The ``parameters`` schema is the
    grammar-safe copy (:func:`_strip_keywords`); local ``$defs``/``$ref`` are kept as the
    caller wrote them (an opt-in caller pre-inlines via :func:`inline_tool_refs`)."""
    if not tools:
        return None
    out: list[dict] = []
    for t in tools:
        out.append({
            "type": "function",
            "function": {
                "name": t.get("name", ""),
                "description": t.get("description", ""),
                "parameters": _strip_keywords(
                    t.get("input_schema") or t.get("parameters") or {"type": "object"}),
            },
        })
    return out


#: Anthropic ``tool_choice.type`` → OpenAI string mode (the named form is handled
#: separately). OpenAI accepts ``"none" | "auto" | "required"`` or
#: ``{"type":"function","function":{"name":…}}`` (vLLM "Named Function Calling").
_ANTHROPIC_TOOL_CHOICE_MODE = {"auto": "auto", "any": "required", "none": "none"}


def anthropic_tool_choice_to_openai(
    tool_choice: Any, offered: list[dict] | None = None,
) -> Any:
    """Translate the gateway's anthropic-shaped ``tool_choice`` to the OpenAI shape.

    Callers build ``{"type": "tool", "name": X}`` (anthropic). Sent verbatim to an
    OpenAI-compatible server it is a schema violation: ollama silently ignores it
    (so the force was never applied), a strict server (vLLM behind FPT Cloud
    marketplace) rejects the whole request with HTTP 400. Already-OpenAI values pass
    through unchanged; anything else fails loud instead of reaching the wire.

    TD-0350: when ``offered`` (the translated OpenAI tools) holds exactly ONE tool and
    the force names it, send ``"required"`` — semantically identical, and it avoids the
    named-function path that self-hosted servers answer with a runaway/empty turn."""
    if tool_choice is None or isinstance(tool_choice, str):
        return tool_choice
    if not isinstance(tool_choice, dict):
        raise ValueError(f"unsupported tool_choice: {tool_choice!r}")
    kind = tool_choice.get("type")
    if kind == "function":
        return tool_choice
    if kind == "tool" and tool_choice.get("name"):
        names = [((t or {}).get("function") or {}).get("name") for t in offered or []]
        if names == [tool_choice["name"]]:
            return "required"
        return {"type": "function", "function": {"name": tool_choice["name"]}}
    if kind in _ANTHROPIC_TOOL_CHOICE_MODE:
        return _ANTHROPIC_TOOL_CHOICE_MODE[kind]
    raise ValueError(f"unsupported tool_choice: {tool_choice!r}")


def _tool_use_call(block: Any) -> dict[str, Any] | None:
    """One anthropic ``tool_use`` block (dict OR SDK/compat object) → OpenAI
    ``tool_calls`` entry. Returns ``None`` for anything that is not a tool_use."""
    get = block.get if isinstance(block, dict) else lambda k, d=None: getattr(block, k, d)
    if get("type") != "tool_use":
        return None
    return {
        "id": str(get("id") or ""),
        "type": "function",
        "function": {
            "name": str(get("name") or ""),
            # OpenAI carries arguments as a JSON *string*, anthropic as an object.
            "arguments": json.dumps(get("input") or {}, ensure_ascii=False),
        },
    }


def _blocks_to_openai_messages(role: str, blocks: list[Any]) -> list[dict[str, Any]]:
    """Translate ONE anthropic block-list message into OpenAI message(s).

    * assistant ``tool_use`` blocks → a single assistant message carrying
      ``tool_calls`` (text blocks fold into its ``content``).
    * user ``tool_result`` blocks → one ``role="tool"`` message EACH, keyed by
      ``tool_call_id`` (OpenAI has no multi-result user message).
    """
    texts: list[str] = []
    tool_calls: list[dict[str, Any]] = []
    tool_results: list[dict[str, Any]] = []
    for block in blocks:
        get = block.get if isinstance(block, dict) else lambda k, d=None: getattr(block, k, d)
        btype = get("type")
        if btype == "text":
            texts.append(str(get("text") or ""))
        elif btype == "tool_use":
            call = _tool_use_call(block)
            if call:
                tool_calls.append(call)
        elif btype == "tool_result":
            content = get("content")
            tool_results.append({
                "role": "tool",
                "tool_call_id": str(get("tool_use_id") or ""),
                "content": content if isinstance(content, str)
                else json.dumps(content, ensure_ascii=False, default=str),
            })
    out: list[dict[str, Any]] = []
    if tool_calls:
        # OpenAI requires `content` present; null is the canonical "tool-only" turn.
        out.append({"role": "assistant",
                    "content": "".join(texts) or None,
                    "tool_calls": tool_calls})
    elif texts or not tool_results:
        out.append({"role": role, "content": "".join(texts)})
    out.extend(tool_results)
    return out


def anthropic_history_to_openai(
    history: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Normalise an agentic transcript to pure OpenAI messages.

    The gateway's agentic loop (``chat_worker._agentic_turn``) extends history with
    ANTHROPIC-shaped turns — an assistant message whose ``content`` is a list of
    ``tool_use`` blocks, then a user message whose ``content`` is a list of
    ``tool_result`` blocks. Passed verbatim to an OpenAI-compatible endpoint those
    are a schema violation (no ``tool_calls`` / no ``role="tool"``), so the model
    never sees its own tool round: the loop then stalls with an empty reply.
    Plain string-content messages pass through untouched, so the non-tool path is
    byte-identical to before.
    """
    out: list[dict[str, Any]] = []
    for msg in history or []:
        if not isinstance(msg, dict):
            continue
        content = msg.get("content")
        role = str(msg.get("role") or "user")
        if isinstance(content, list):
            out.extend(_blocks_to_openai_messages(role, content))
        else:
            out.append(msg)
    return out


def build_messages(system_prompt: str, user_prompt: Any,
                   history: list[dict[str, Any]] | None,
                   user_content: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Assemble the OpenAI ``messages`` array: a leading ``system`` message (when
    given), the prior ``history``, then the dynamic ``user`` prompt.

    When ``user_content`` is given (a multimodal parts array — text + image_url
    parts, Stage-4 vision) it becomes the user message ``content`` verbatim;
    otherwise the plain ``user_prompt`` string is used (text path UNCHANGED).

    ``history`` and ``user_prompt`` are run through
    :func:`anthropic_history_to_openai` because the agentic loop feeds back
    ANTHROPIC-shaped tool turns (``tool_use`` / ``tool_result`` block lists). A
    string prompt and string-content history are passed through unchanged, so the
    plain text path is byte-identical.
    """
    messages: list[dict[str, Any]] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.extend(anthropic_history_to_openai(history))
    if user_content is not None:
        messages.append({"role": "user", "content": user_content})
    elif isinstance(user_prompt, list):
        # A tool-result round: becomes role="tool" message(s), not a user message.
        messages.extend(anthropic_history_to_openai([{"role": "user", "content": user_prompt}]))
    else:
        messages.append({"role": "user", "content": user_prompt})
    return messages


def _with_image_budget(payload: dict[str, Any], image_tokens: int | None) -> None:
    """Put the per-call vision budget on an image request (spec ocr-core-quality R-2).

    vLLM merges the request's ``mm_processor_kwargs`` with the engine-level ones (Context7
    ``ChatCompletionRequest.mm_processor_kwargs``); Gemma 4 reads ``max_soft_tokens``. Other
    keys an operator put in ``LLM_EXTRA_BODY_<TIER>.mm_processor_kwargs`` are kept; the
    call's budget wins. A budget the server cannot serve fails the call loudly (HTTP 400),
    never a silent downgrade here. Called only when an image part is on the wire."""
    if image_tokens is None:
        return
    if isinstance(image_tokens, bool) or not isinstance(image_tokens, int) or image_tokens <= 0:
        raise ValueError(f"image_tokens must be a positive int, got {image_tokens!r}")
    base = payload.get("mm_processor_kwargs") or {}
    if not isinstance(base, dict):
        raise ValueError("LLM_EXTRA_BODY mm_processor_kwargs must be a JSON object")
    payload["mm_processor_kwargs"] = {**base, "max_soft_tokens": image_tokens}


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
    image_tokens: int | None = None,
) -> tuple[str, dict[str, int], dict[str, Any]]:
    """Call an OpenAI-compatible ``/chat/completions`` endpoint synchronously.

    When ``images`` is given (Stage-4 vision) the user message is built as a
    multimodal ``content`` array ``[{type:text},{type:image_url,...}]`` per
    ``image_mode`` (inline base64 for local ollama / url passthrough for a remote
    VL server). ``images=None`` → the plain text path, UNCHANGED.
    ``image_tokens`` (ocr-core-quality R-2) sets the vision budget of THIS call — see
    :func:`_with_image_budget`; ``None`` leaves the body unchanged.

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
    if user_content is not None:  # an image survived the fetch/guard
        _with_image_budget(payload, image_tokens)
    oai_tools = anthropic_tools_to_openai(tools)
    if oai_tools:
        payload["tools"] = oai_tools
        if tool_choice:
            payload["tool_choice"] = anthropic_tool_choice_to_openai(tool_choice, oai_tools)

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
        # AD-6: a reasoning model can emit its channel control tokens INTO the visible
        # content (``<|channel>thought … <channel|>``). Strip here — the gateway is the
        # one place every feature funnels through, so no caller can forget it and no
        # consumer re-implements the regex (rules §13.1.3).
        text = strip_thinking_markers(msg.get("content") or "", path="blocking")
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
