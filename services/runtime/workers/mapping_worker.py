"""LangGraph MappingWorker backed by Anthropic Claude.

The worker runs a tiny two-node LangGraph:

    suggest  →  confirm

* ``suggest`` calls Anthropic Claude with a JSON-output prompt. On any failure
  (missing API key, network error, JSON parse error, missing langgraph /
  anthropic dependency) it falls back to the deterministic
  ``services.runtime.preview.suggest_mapping`` heuristic and records the
  fallback cause in ``reasoning``.
* ``confirm`` is a guardrail node that flips
  ``requires_human_confirmation=True`` so the UI / executor always pause for
  human review — AI suggests, humans confirm (Architecture Board guardrail).
"""
from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass, field
from typing import Any

from ..preview import suggest_mapping

logger = logging.getLogger(__name__)

# ── Observability counter (thread-safe) ─────────────────────────────────────
_fallback_lock = threading.Lock()
_MAPPING_FALLBACK_COUNT: int = 0


def get_fallback_count() -> int:
    """Return the total number of times the heuristic fallback has been triggered.

    Readable by tests and health-check endpoints to assert fallback behaviour.
    Thread-safe.
    """
    with _fallback_lock:
        return _MAPPING_FALLBACK_COUNT


def reset_fallback_count() -> None:
    """Reset counter — for test isolation only."""
    global _MAPPING_FALLBACK_COUNT
    with _fallback_lock:
        _MAPPING_FALLBACK_COUNT = 0


_PROMPT_TEMPLATE = """You are a data-mapping assistant. Map target columns to the best source column.

Mapping kind: {kind}
Source columns: {sources}
Target columns: {targets}

Return ONLY a JSON object with the shape:
{{"mapping": {{"<target>": "<source>", ...}}, "confidence": <float 0..1>, "reasoning": "<one short sentence>"}}

Only include target keys that have a confident match. Do not wrap the JSON in markdown.
"""


@dataclass(frozen=True)
class MappingSuggestion:
    kind: str
    mapping: dict[str, str]
    confidence: float
    requires_human_confirmation: bool = True
    reasoning: str = ""


# ── Internal state for the LangGraph nodes ─────────────────────────────────────
@dataclass
class _State:
    kind: str
    source_columns: list[str]
    target_columns: list[str]
    mapping: dict[str, str] = field(default_factory=dict)
    confidence: float = 0.0
    reasoning: str = ""
    requires_human_confirmation: bool = False


def _heuristic_fallback(state: _State, cause: str) -> _State:
    global _MAPPING_FALLBACK_COUNT
    with _fallback_lock:
        _MAPPING_FALLBACK_COUNT += 1
    logger.warning("mapping_worker: fallback triggered — %s", cause)
    mapping = suggest_mapping(state.source_columns, state.target_columns)
    confidence = round(len(mapping) / max(len(state.target_columns), 1), 3)
    state.mapping = mapping
    state.confidence = confidence
    state.reasoning = f"heuristic fallback: {cause}"
    return state


def _call_llm(state: _State) -> _State:
    """`suggest` node: call LLMService, fall back to heuristic on any failure."""
    from ..ai import LLMService, LLMUnavailableError

    prompt = _PROMPT_TEMPLATE.format(
        kind=state.kind,
        sources=json.dumps(state.source_columns),
        targets=json.dumps(state.target_columns),
    )

    try:
        resp = LLMService().complete(
            feature="map_columns",
            system_prompt="You are a data-mapping assistant. Return only valid JSON.",
            user_prompt=prompt,
            model_tier="light",
            cache_static=False,
        )
    except LLMUnavailableError as exc:
        return _heuristic_fallback(state, f"llm error: {exc}")
    except Exception as exc:
        return _heuristic_fallback(state, f"llm error: {exc}")

    try:
        parsed = _parse_json(resp.text)
        mapping = {
            str(k): str(v)
            for k, v in parsed.get("mapping", {}).items()
            if k in state.target_columns and v in state.source_columns
        }
        confidence = float(parsed.get("confidence", 0.0))
        confidence = max(0.0, min(1.0, confidence))
        reasoning = str(parsed.get("reasoning", "")).strip() or f"llm:{resp.model}"
        state.mapping = mapping
        state.confidence = round(confidence, 3)
        state.reasoning = reasoning
        return state
    except Exception as exc:
        return _heuristic_fallback(state, f"parse error: {exc}")


def _parse_json(text: str) -> dict:
    text = text.strip()
    # Trim fenced code blocks if any
    if text.startswith("```"):
        lines = text.splitlines()
        # drop first fence
        lines = lines[1:]
        # drop trailing fence
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return json.loads(text)


def _confirm(state: _State) -> _State:
    """`confirm` node — flip the human-confirmation guardrail."""
    state.requires_human_confirmation = True
    return state


def _build_graph():
    """Build the LangGraph StateGraph if langgraph is available.

    Returns a compiled graph with `.invoke(state) -> state`, or None if
    langgraph is not installed (caller falls back to sequential calls).
    """
    try:
        from langgraph.graph import StateGraph, END
    except ImportError as exc:
        logger.info("langgraph not installed (%s); using sequential fallback", exc)
        return None

    graph = StateGraph(_State)
    graph.add_node("suggest", _call_llm)
    graph.add_node("confirm", _confirm)
    graph.set_entry_point("suggest")
    graph.add_edge("suggest", "confirm")
    graph.add_edge("confirm", END)
    return graph.compile()


class MappingWorker:
    """LangGraph-based recommend-only mapping worker.

    Public surface unchanged from the previous heuristic implementation —
    callers continue to use ``MappingWorker().suggest(kind=…, source_columns=…,
    target_columns=…)``.
    """

    skill_type: str = "mapping"  # AgentKind removed

    def __init__(self) -> None:
        self._graph = _build_graph()

    def suggest(
        self,
        *,
        kind: str,
        source_columns: list[str],
        target_columns: list[str],
    ) -> MappingSuggestion:
        state = _State(
            kind=kind,
            source_columns=list(source_columns),
            target_columns=list(target_columns),
        )
        if self._graph is not None:
            try:
                result = self._graph.invoke(state)
                # langgraph may return a dict-like; coerce to _State.
                state = _coerce_state(result, state)
            except Exception as exc:
                logger.warning("LangGraph invoke failed: %s — sequential fallback", exc)
                state = _confirm(_call_llm(state))
        else:
            state = _confirm(_call_llm(state))

        return MappingSuggestion(
            kind=state.kind,
            mapping=state.mapping,
            confidence=state.confidence,
            requires_human_confirmation=True,
            reasoning=state.reasoning,
        )


def _coerce_state(result: Any, fallback: _State) -> _State:
    if isinstance(result, _State):
        return result
    if isinstance(result, dict):
        return _State(
            kind=result.get("kind", fallback.kind),
            source_columns=result.get("source_columns", fallback.source_columns),
            target_columns=result.get("target_columns", fallback.target_columns),
            mapping=result.get("mapping", fallback.mapping),
            confidence=result.get("confidence", fallback.confidence),
            reasoning=result.get("reasoning", fallback.reasoning),
            requires_human_confirmation=result.get(
                "requires_human_confirmation", fallback.requires_human_confirmation
            ),
        )
    return fallback


def suggest(
    source_columns: list[str],
    target_columns: list[str],
    kind: str = "MAP",
) -> MappingSuggestion:
    """Module-level convenience wrapper around ``MappingWorker().suggest()``.

    Useful for one-off calls in tests and scripts without constructing the worker manually.
    """
    return MappingWorker().suggest(
        kind=kind,
        source_columns=source_columns,
        target_columns=target_columns,
    )
