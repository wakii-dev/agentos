"""Bounded tool planner for rate tables (spec ``kb-harness-wave-3`` R-6, T-14).

**The model CHOOSES, the code COMPUTES.** The same posture as
:mod:`.kb_condition_audit` — the model only points at a tool and fills its
arguments; every figure in the result comes from a handler. The planner's product
is :class:`TablePlan.results` (grounded values + citations), never the model's
prose: a turn that answers in words ends the loop and its text is **discarded**,
because an unverified number must not reach a composer (R-8 reads ``results``).

**Shaped by the GATE 0 measurement, not by assumption**
(``docs/_handoff/kb-harness-wave-3-stage-3-toolcall-smoke.md``, endpoint
``https://mkp-api.fptcloud.com/v1``, model ``gemma-4-26B-A4B-it``, 2026-10-19):

* native ``tool_calls`` work, including ``tool_choice="auto"`` over the four tools;
* **one call per assistant turn** (9/9 turns) ⇒ *"≤4 tool-call/lượt" is a loop of
  ≤4 TURNS*, each feeding the previous result back through ``history`` — a planner
  written for parallel calls would stop after one tool and never reach
  ``tbl_rate_total``;
* the endpoint accepts the tool-result shape (``assistant.tool_calls`` +
  ``role:"tool"``), and the history must be **question-first**: with the question
  appended after the results the model stopped at the lookup and never computed.

**Bounded + fail-loud.** At most :data:`MAX_TOOL_CALLS` executions and
:data:`MAX_RETRIES` retry per plan. Arguments are validated against the
REGISTERED jsonschema *before* a handler runs (``kb_table_tools.validate_arguments``
— the registry is the one schema source); an invalid call is sent back to the model
ONCE with the validation error, and a second failure **abstains** rather than
guessing. ``ambiguous=true`` from ``tbl_lookup`` ends the plan as
:data:`REASON_ASK_BACK` with the candidates — degrade-to-resolvable, never a
coin-flip between two rows.

**One LLM door.** ``LLMService.complete`` (tier ``standard``, ``temperature=0``) —
the audited gateway that measures cost/tokens for every call. ``complete_with_tool``
is deliberately NOT used: it forces ONE named tool, drops the chosen tool's NAME
(returning only ``tool_input``) and takes no ``history``, so it cannot express an
auto-choice loop. Its empty-turn recovery is still reused *verbatim* —
:func:`~.llm_structured_fallback.recover_tool_input`, with its existing
``agentos_llm_structured_output_fallback_total`` metric — for the one case it was
built for: an assistant turn with neither ``tool_calls`` nor content.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

import jsonschema

from ..tools import kb_table_tools as tools
from ..tools.registry import ToolRegistry

logger = logging.getLogger(__name__)

FEATURE = "kb_table_plan"
MODEL_TIER = "standard"
#: Tool EXECUTIONS one plan may perform (spec R-6: "bounded ≤4 tool-call/lượt").
MAX_TOOL_CALLS = 4
#: Retries for a schema-invalid call (spec: "sai schema ⇒ sửa 1 lần rồi abstain").
MAX_RETRIES = 1
#: Assistant turns one plan may take. The loop needs a turn per tool call plus the
#: closing turn, and a repair turn does not buy a call — so this is derived, not a
#: second knob.
MAX_TURNS = MAX_TOOL_CALLS + MAX_RETRIES + 1
MAX_TOKENS = 1024

REASON_DONE = "done"                  # model finished; results carry the numbers
REASON_BUDGET = "budget_exhausted"    # hit MAX_TOOL_CALLS
REASON_ASK_BACK = "ask_back"          # ambiguous coordinate → ask the user
REASON_ABSTAIN_SCHEMA = "abstain_schema"   # invalid args twice
REASON_ABSTAIN_EMPTY = "abstain_empty"     # empty turn, recovery failed
REASON_TOOL_ERROR = "tool_error"      # a handler raised

SYSTEM_PROMPT = (
    "Bạn là bộ chọn công cụ cho bảng định mức nội bộ. Bạn CHỈ chọn công cụ và điền "
    "tham số; bạn KHÔNG BAO GIỜ tự trả một con số.\n"
    "Quy tắc:\n"
    "1. Chưa biết bảng có trục nào thì gọi tbl_describe trước.\n"
    "2. Mọi đơn giá phải lấy từ tbl_lookup. tbl_rate_total KHÔNG tự tra — truyền "
    "đúng con số tbl_lookup vừa trả vào tham số rate.\n"
    "3. Số ngày lấy từ tbl_date_span, không tự đếm.\n"
    "4. Nếu kết quả trả ambiguous hoặc thiếu dữ kiện để điền tham số, hãy dừng và "
    "nói rõ còn thiếu gì — KHÔNG đoán.\n"
    "5. Tối đa 4 lần gọi công cụ cho một câu hỏi."
)


@dataclass(frozen=True)
class ToolRun:
    """One executed tool call — the audit row of a plan."""

    tool: str
    arguments: dict[str, Any]
    result: dict[str, Any]

    @property
    def citation(self) -> dict[str, Any] | None:
        cite = self.result.get("citation")
        return cite if isinstance(cite, dict) else None


@dataclass(frozen=True)
class TablePlan:
    """What the planner produced: grounded tool results + why it stopped."""

    reason: str
    results: tuple[ToolRun, ...] = ()
    candidates: tuple[str, ...] = ()
    message: str = ""
    turns: int = 0

    @property
    def ok(self) -> bool:
        """Did the plan end with usable grounded results?"""
        return self.reason in (REASON_DONE, REASON_BUDGET) and bool(self.results)

    @property
    def needs_ask_back(self) -> bool:
        return self.reason == REASON_ASK_BACK

    def numbers(self) -> tuple[dict[str, Any], ...]:
        """Every number this plan grounded, with where it came from (R-8 input).

        TD-0552 (ADR-0074 §Decision 5): the set of result fields that carry a
        number has ONE definition — :data:`kb_number_grounding.TOOL_VALUE_FIELDS` —
        read here rather than re-declared, so the two readings cannot drift. The
        call's ``arguments`` ride along because the verifier's claim layer needs
        them to judge a calculator (a ``total`` is only grounded when its numeric
        arguments are); ``numbers()``'s historical shape (``tool``/``field``/
        ``value``/``citation``) is preserved, ``arguments`` is additive.
        """
        from .kb_number_grounding import TOOL_VALUE_FIELDS

        out: list[dict[str, Any]] = []
        for run in self.results:
            for field_name in TOOL_VALUE_FIELDS:
                value = run.result.get(field_name)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    out.append({"tool": run.tool, "field": field_name, "value": value,
                                "citation": run.citation, "arguments": dict(run.arguments)})
        return tuple(out)


@dataclass
class _Turn:
    """Mutable loop state — kept in one object so the loop body stays readable."""

    history: list[dict[str, Any]] = field(default_factory=list)
    runs: list[ToolRun] = field(default_factory=list)
    retries: int = 0
    turns: int = 0


def _count(reason: str) -> None:
    """Count one terminal reason. Best-effort (observability never breaks a plan)."""
    try:
        tools.KB_TOOL_PLANNER.labels(reason=reason).inc()
    except Exception:  # noqa: BLE001 — metrics are best-effort, never fatal
        logger.debug("kb tool planner metric emit failed", exc_info=True)


def tool_schemas(registry: ToolRegistry | None = None) -> list[dict[str, Any]]:
    """The four tools in the gateway's tool shape, read FROM THE REGISTRY.

    The model is shown exactly the descriptor the gate validates against, so prompt
    and validation cannot drift (G4 boundary rule).
    """
    reg = registry or ToolRegistry.get_instance()
    out: list[dict[str, Any]] = []
    for name in tools.TOOL_NAMES:
        descriptor = reg.lookup(name)
        if descriptor is None:
            raise KeyError(
                f"tool {name!r} is not registered — call "
                "tools.builtin_tools.register_builtin_tools() first")
        out.append({"name": descriptor.name, "description": descriptor.description,
                    "input_schema": descriptor.input_schema})
    return out


def _tool_calls_of(resp: Any) -> list[dict[str, Any]]:
    """The assistant turn's ``tool_calls``, openai_compat shape.

    Reads ``raw_response['raw']`` because the gateway's convenience field keeps only
    ``tool_calls[0].arguments`` and throws the NAME away — and the name is the whole
    point of an auto-choice planner. Measured: at most one entry per turn.
    """
    raw = getattr(resp, "raw_response", None)
    if not isinstance(raw, dict):
        return []
    body = raw.get("raw")
    if not isinstance(body, dict):
        return []
    choices = body.get("choices") or []
    message = (choices[0].get("message") or {}) if choices else {}
    return [c for c in (message.get("tool_calls") or []) if isinstance(c, dict)]


def _parse_call(call: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    """``(tool name, arguments)`` from one ``tool_calls`` entry; ``None`` args when
    the model emitted something that is not a JSON object."""
    fn = call.get("function") or {}
    name = str(fn.get("name") or "")
    raw = fn.get("arguments")
    if isinstance(raw, dict):
        return name, raw
    try:
        parsed = json.loads(str(raw or ""))
    except (json.JSONDecodeError, ValueError):
        return name, None
    return name, parsed if isinstance(parsed, dict) else None


def _recover_empty(llm: Any, *, user_prompt: str, schemas: list[dict[str, Any]],
                   first_text: str, metadata: dict | None,
                   registry: ToolRegistry | None) -> tuple[str, dict[str, Any]] | None:
    """An EMPTY assistant turn → reuse ``recover_tool_input`` VERBATIM.

    The recovered object is matched against each registered input schema in order and
    the FIRST that validates wins. That is deterministic rather than a guess: the four
    schemas are mutually exclusive by construction (``additionalProperties: false``
    plus disjoint ``required`` sets), so at most one can accept a given object.
    """
    from .llm_structured_fallback import recover_tool_input

    recovered = recover_tool_input(
        llm, feature=FEATURE, system_prompt=SYSTEM_PROMPT, user_prompt=user_prompt,
        tools=schemas, model_tier=MODEL_TIER, cache_static=True, metadata=metadata,
        max_tokens=MAX_TOKENS, first_text=first_text)
    if not recovered:
        return None
    for name in tools.TOOL_NAMES:
        try:
            tools.validate_arguments(name, recovered, registry)
        except jsonschema.ValidationError:
            continue
        logger.info("kb_table_planner recovered an empty turn as %s", name)
        return name, recovered
    logger.warning("kb_table_planner could not map a recovered object to any tool")
    return None


def _append_result(state: _Turn, call: dict[str, Any], payload: Any) -> None:
    """Feed one tool result back in the OpenAI tool shape (measured as accepted)."""
    state.history.append({"role": "assistant", "content": None, "tool_calls": [call]})
    state.history.append({
        "role": "tool", "tool_call_id": call.get("id") or f"call_{state.turns}",
        "content": json.dumps(payload, ensure_ascii=False, default=str)})


def _execute(name: str, arguments: dict[str, Any], *, conn: Any, tenant_id: str,
             scope_ids: Sequence[int] | None) -> dict[str, Any]:
    """Run one handler. Identity is passed by US, never by the model."""
    handler = tools.HANDLERS[name]
    kwargs = dict(arguments)
    if name not in tools.DB_FREE_TOOLS:
        kwargs.update(conn=conn, tenant_id=tenant_id, scope_ids=scope_ids)
    result = handler(**kwargs)
    tools.validate_result(name, result)
    return result


def plan(
    question: str, *, conn: Any = None, tenant_id: str = "",
    scope_ids: Sequence[int] | None = None, table_hint: str = "",
    llm: Any = None, registry: ToolRegistry | None = None,
    metadata: dict | None = None, unredact: Callable[[Any], Any] | None = None,
) -> TablePlan:
    """Resolve ``question`` into grounded tool results. ≤4 tool calls, ≤1 retry.

    ``conn`` / ``tenant_id`` / ``scope_ids`` are the server-side identity handed to
    the DB tools; ``table_hint`` names the table the retrieval layer already picked
    (the planner does not search for tables). Returns a :class:`TablePlan` — never
    raises for a model/tool fault: every failure is a terminal ``reason`` a composer
    can act on.

    ``question`` reaches the model as given, so the caller passes it REDACTED and
    hands ``unredact`` (the turn's ``TurnRedaction.unredact_obj``) to restore the
    model's tool arguments before validation and execution.
    """
    from .llm_service import LLMService

    service = llm or LLMService()
    schemas = tool_schemas(registry)
    user_prompt = question if not table_hint else (
        f"{question}\n\n(Bảng liên quan: table_key='{table_hint}')")
    state = _Turn(history=[{"role": "user", "content": user_prompt}])

    while state.turns < MAX_TURNS:
        state.turns += 1
        resp = service.complete(
            feature=FEATURE, system_prompt=SYSTEM_PROMPT, user_prompt=user_prompt,
            history=list(state.history), tools=schemas, tool_choice={"type": "auto"},
            model_tier=MODEL_TIER, temperature=0, max_tokens=MAX_TOKENS,
            metadata=metadata)
        calls = _tool_calls_of(resp)
        text = str(getattr(resp, "text", "") or "")

        if not calls:
            if text.strip():
                # The model answered in prose. Its words are NOT the answer (R-6:
                # the model never returns a number) — the loop just ends here and the
                # composer works from `results`.
                return _finish(state, REASON_DONE)
            recovered = _recover_empty(
                service, user_prompt=user_prompt, schemas=schemas, first_text=text,
                metadata=metadata, registry=registry)
            if recovered is None:
                return _finish(state, REASON_ABSTAIN_EMPTY,
                               message="model trả lượt rỗng, không phục hồi được")
            name, arguments = recovered
            calls = [{"id": f"recovered_{state.turns}",
                      "function": {"name": name,
                                   "arguments": json.dumps(arguments, ensure_ascii=False)}}]

        # Measured: one call per turn. Anything extra is still bounded by the budget.
        for call in calls[: max(0, MAX_TOOL_CALLS - len(state.runs))]:
            name, arguments = _parse_call(call)
            if unredact is not None and arguments is not None:
                arguments = unredact(arguments)
            if name not in tools.HANDLERS or arguments is None:
                error = (f"tool {name!r} không tồn tại" if name not in tools.HANDLERS
                         else "arguments không phải JSON object")
                outcome = _repair_or_abstain(state, call, error)
                if outcome is not None:
                    return outcome
                break
            try:
                tools.validate_arguments(name, arguments, registry)
            except jsonschema.ValidationError as exc:
                outcome = _repair_or_abstain(state, call, f"arguments sai schema: {exc.message}")
                if outcome is not None:
                    return outcome
                break
            try:
                result = _execute(name, arguments, conn=conn, tenant_id=tenant_id,
                                  scope_ids=scope_ids)
            except (ValueError, TypeError, KeyError) as exc:
                # A handler refusing bad input is a MODEL error: hand the message back
                # once (it is deterministic and names the missing field), then abstain.
                outcome = _repair_or_abstain(state, call, f"{type(exc).__name__}: {exc}")
                if outcome is not None:
                    return outcome
                break
            except jsonschema.ValidationError as exc:  # a handler drifted from its schema
                logger.error("kb tool %s returned an off-schema result: %s", name, exc.message)
                return _finish(state, REASON_TOOL_ERROR, message=f"{name}: {exc.message}")
            state.runs.append(ToolRun(tool=name, arguments=dict(arguments), result=result))
            _append_result(state, call, result)
            if result.get("ambiguous"):
                cands = tuple(str(c) for c in (result.get("candidates") or ()))
                return _finish(state, REASON_ASK_BACK, candidates=cands,
                               message="toạ độ chưa đủ xác định — cần hỏi lại")
            if len(state.runs) >= MAX_TOOL_CALLS:
                return _finish(state, REASON_BUDGET)

    return _finish(state, REASON_BUDGET if state.runs else REASON_ABSTAIN_EMPTY)


def _repair_or_abstain(state: _Turn, call: dict[str, Any],
                       error: str) -> TablePlan | None:
    """One repair turn for an invalid call, then abstain. ``None`` = retry granted.

    The error text goes back as the tool's own result, so the correction travels the
    same channel as a real result (no second prompt path), and the repair turn does
    NOT consume a tool-call from the budget — it produced no grounded value.
    """
    if state.retries >= MAX_RETRIES:
        logger.warning("kb_table_planner abstains after a repeated invalid call: %s", error)
        return _finish(state, REASON_ABSTAIN_SCHEMA, message=error)
    state.retries += 1
    _append_result(state, call, {"error": error,
                                 "hint": "Sửa đúng input_schema của tool rồi gọi lại."})
    return None


def _finish(state: _Turn, reason: str, *, candidates: tuple[str, ...] = (),
            message: str = "") -> TablePlan:
    _count(reason)
    return TablePlan(reason=reason, results=tuple(state.runs), candidates=candidates,
                     message=message, turns=state.turns)


__all__ = [
    "FEATURE", "MAX_RETRIES", "MAX_TOKENS", "MAX_TOOL_CALLS", "MAX_TURNS",
    "MODEL_TIER", "REASON_ABSTAIN_EMPTY", "REASON_ABSTAIN_SCHEMA", "REASON_ASK_BACK",
    "REASON_BUDGET", "REASON_DONE", "REASON_TOOL_ERROR", "SYSTEM_PROMPT", "TablePlan",
    "ToolRun", "plan", "tool_schemas",
]
