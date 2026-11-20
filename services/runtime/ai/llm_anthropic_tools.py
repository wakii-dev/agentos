"""Anthropic request shaping per tier capability: tool use (#2306, ADR-0084) and
sampling/effort (#2358, :func:`anthropic_sampling`).

Some Anthropic models refuse forced tool use: ``tool_choice`` ``{type: "tool"}`` and
``{type: "any"}`` return HTTP 400 (claude-opus-5-5). A tier declares that with
``LLM_TOOL_CHOICE_<TIER>=auto`` (``config_llm._llm_anthropic_knob``); for such a tier the
gateway sends ``tool_choice: auto`` (at most one call) plus one system line naming the tool,
and ``llm_structured_fallback.tool_path_input`` recovers a reply that did not call it. A
``forced`` tier (the default) gets the request it always got, byte for byte.

``strict: true`` is NOT added to the tool: strict tool use needs ``additionalProperties:
false`` on every object and refuses array bounds such as ``minItems: 3`` / ``maxItems: 5``
(the FAQ proposer schema), so it would 400; schema validity stays with the callers'
deterministic verifiers (e.g. the FAQ gate).

Kept out of ``llm_service`` for its 500-LOC budget; called only from its anthropic branch.
"""
from __future__ import annotations

from typing import Any

#: ``tier_cfg["tool_choice"]`` value that turns a forced tool call into ``auto``.
TOOL_CHOICE_AUTO = "auto"
#: ``tier_cfg["sampling"]`` value that drops ``temperature`` from the request.
SAMPLING_NONE = "none"
_FORCED_TYPES = ("tool", "any")


def anthropic_tool_request(
    tier_cfg: dict, system_prompt: str, tool_choice: dict | None,
) -> tuple[str, dict | None]:
    """``(system_prompt, tool_choice)`` to send on the anthropic branch.

    Unchanged unless the tier is ``auto`` AND the caller forced a tool; then the forced
    choice becomes ``{type: "auto", disable_parallel_tool_use: true}`` and the system
    prompt gains one fixed line (fixed per tool name, so prompt caching still hits)."""
    if (tier_cfg.get("tool_choice") != TOOL_CHOICE_AUTO or not tool_choice
            or tool_choice.get("type") not in _FORCED_TYPES):
        return system_prompt, tool_choice
    name = tool_choice.get("name")
    target = f"the tool `{name}`" if name else "one of the provided tools"
    line = f"\n\nAnswer ONLY by calling {target} exactly once; do not answer in text."
    return system_prompt + line, {"type": "auto", "disable_parallel_tool_use": True}


def anthropic_sampling(tier_cfg: dict, temperature: float | None) -> dict[str, Any]:
    """Sampling/effort kwargs for the Messages API per tier capability (#2358): the caller's
    ``temperature`` unless the tier is ``LLM_SAMPLING_<TIER>=none`` (Claude 5.5 answers it with
    HTTP 400), plus ``output_config.effort`` when ``LLM_EFFORT_<TIER>`` is set. A tier with
    neither knob gets exactly the kwargs it always got."""
    out: dict[str, Any] = {}
    if temperature is not None and tier_cfg.get("sampling") != SAMPLING_NONE:
        out["temperature"] = temperature
    if tier_cfg.get("effort"):
        out["output_config"] = {"effort": tier_cfg["effort"]}
    return out


def response_text(resp: Any) -> str:
    """All ``text`` blocks of a Messages response, joined. A model with thinking always on
    puts a ``thinking`` block first, so ``content[0].text`` would read as empty."""
    parts = [getattr(b, "text", None) for b in getattr(resp, "content", None) or []]
    return "".join(p for p in parts if isinstance(p, str))


__all__ = ["SAMPLING_NONE", "TOOL_CHOICE_AUTO", "anthropic_sampling", "anthropic_tool_request",
           "response_text"]
