"""IR-7 — light-tier slot filling, schema-checked and grounded (spec R-9, SDD 3.5).

Harness components: **Validation** around a model call. The model may PROPOSE a value
for a string / enum / number slot that the deterministic pass (:mod:`.slots`) left
empty; it never decides anything:

* one forced tool-call through the ONE LLM door (``ai.gateway.call_tool``: redact →
  injection-defend → forced tool → audit), feature ``intent.slot_fill`` (tier
  ``light`` in ``llm_feature_tier``), on the already-REDACTED turn;
* each returned value is validated against the slot's schema (type, ``pattern``,
  ``values``, length) with ``jsonschema``;
* each value must APPEAR in the turn (accent-folded substring; a number as a stand-alone
  number) — a value the user did not write is refused, never filled "silently"
  (R-9: 0 values not in the utterance);
* the accepted values are model OUTPUT shown back on the plan card, so they pass the
  output guard (``guard.check_output``, R-4) with the turn's surface — fail-CLOSED: a
  block, an escalate or a guard fault drops every proposed value and the slots are asked;
* any fault (tier down, empty tool input, leftover redaction sentinel) ⇒ no value, a
  metered refusal, and the slot is asked.

Runs only after the label is chosen (R-0: an exception by design, not routing) and only
when the tenant switched ``intent.slot_model_fill`` on.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Sequence

from .slot_values import fold

logger = logging.getLogger("agentos.runtime.intent.slot_model")

FEATURE = "intent.slot_fill"
TOOL_NAME = "fill_slots"
MAX_TOKENS = 256
#: A redaction sentinel the model echoed without its guillemets (``NAME_1`` for ``«NAME_1»``,
#: ``ai.redactor``'s bare form). #2507: such a value is grounded in the REDACTED text the model
#: saw, so ``grounded`` alone let ``monitor = "NAME_1"`` through to the W1-01 card.
_BARE_SENTINEL = re.compile(r"(?<![\w«])([A-Z]+(?:_[A-Z]+)*_\d+)(?![\w»])")

_SYSTEM = (
    "Bạn điền giá trị cho các trường của một quy trình từ ĐÚNG câu người dùng đã viết. "
    "Chỉ chép lại nguyên văn giá trị có trong câu. Trường nào câu không nêu rõ thì trả "
    "null. Không suy đoán, không tính toán, không đổi định dạng."
)


def _property(spec: Any) -> dict[str, Any]:
    from .slots import KIND_ENUM, KIND_NUMBER

    if spec.kind == KIND_NUMBER:
        prop: dict[str, Any] = {"type": ["integer" if spec.type == "integer" else "number",
                                         "null"]}
    elif spec.kind == KIND_ENUM:
        prop = {"type": ["string", "null"], "enum": [*spec.choices, None]}
    else:
        prop = {"type": ["string", "null"]}
        if spec.effective_pattern:
            prop["pattern"] = spec.effective_pattern
        if spec.max_length is not None:
            prop["maxLength"] = spec.max_length
    if spec.description:
        prop["description"] = spec.description
    return prop


def tool_schema(specs: Sequence[Any]) -> dict[str, Any]:
    """The forced tool: one nullable property per open slot, nothing else."""
    return {"name": TOOL_NAME, "description": "Điền giá trị các trường từ câu người dùng.",
            "input_schema": {"type": "object", "additionalProperties": False,
                             "properties": {s.name: _property(s) for s in specs},
                             "required": [s.name for s in specs]}}


def grounded(value: Any, text: str) -> bool:
    """``value`` is written in ``text`` (folded; numbers as stand-alone numbers)."""
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        literal = str(int(value)) if float(value).is_integer() else str(value)
        return re.search(rf"(?<![\w.,]){re.escape(literal)}(?![\w.,])", text) is not None
    folded_value = fold(str(value)).strip()
    return bool(folded_value) and folded_value in fold(text)


def _echoes_sentinel(value: Any, text: str) -> bool:
    """``value`` carries a redaction sentinel of ``text`` (``NAME_1`` where ``text`` has
    ``«NAME_1»``): a masked identity, never a value the person wrote."""
    return any(f"«{token}»" in (text or "") for token in _BARE_SENTINEL.findall(str(value)))


def validate(specs: Sequence[Any], data: Any, text: str) -> tuple[dict[str, Any], list[str]]:
    """``(accepted values, refused slot names)`` for a model's tool input. Pure."""
    import jsonschema

    accepted: dict[str, Any] = {}
    refused: list[str] = []
    data = data if isinstance(data, dict) else {}
    for spec in specs:
        value = data.get(spec.name)
        if value is None:
            continue
        try:
            jsonschema.validate(value, _property(spec))
        except jsonschema.ValidationError:
            refused.append(spec.name)
            continue
        if "«" in str(value) or _echoes_sentinel(value, text) or not grounded(value, text):
            refused.append(spec.name)
            continue
        accepted[spec.name] = value
    return accepted, refused


def output_allowed(text: str, values: dict[str, Any], *, conn: Any, surface: str | None,
                   tenant_id: str, turn_id: str | None) -> bool:
    """R-4 on the proposed values (fail-CLOSED: only an ``allow`` verdict lets them out)."""
    from services.runtime.ai import guard

    from .metrics import count_error

    answer = "\n".join(f"{name}: {value}" for name, value in values.items())
    try:
        verdict = guard.check_output(text, answer, conn=conn,
                                     surface=surface or guard.SURFACE_INTENT,
                                     tenant_id=tenant_id, turn_id=turn_id)
    except Exception as exc:  # noqa: BLE001 - a guard fault holds the values; metered
        count_error("slot_fill_guard", type(exc).__name__)
        return False
    return verdict.action == "allow"


def model_fill(specs: Sequence[Any], text: str, *, tenant_id: str, llm: Any = None,
               conn: Any = None, surface: str | None = None,
               turn_id: str | None = None) -> tuple[dict[str, Any], list[str]]:
    """Ask the light tier for ``specs``; return only validated, grounded AND output-guarded
    values (``conn`` / ``surface`` / ``turn_id`` = the turn's guard context)."""
    from services.runtime.ai.gateway import call_tool
    from services.runtime.ai.redactor import RedactionPolicy

    from .metrics import INTENT_SLOT_FILL, count, count_error

    if not specs:
        return {}, []
    try:
        if llm is None:
            from services.runtime.ai import LLMService

            llm = LLMService()
        outcome = call_tool(
            llm, feature=FEATURE, system_prompt=_SYSTEM,
            payload={"utterance": text,
                     "fields": [{"name": s.name, "description": s.description}
                                for s in specs]},
            tool=tool_schema(specs),
            policy=RedactionPolicy(domain="platform", feature="intent.gateway",
                                   mask_identity=True),
            tenant_id=tenant_id, restore=False, max_tokens=MAX_TOKENS)
    except Exception as exc:  # noqa: BLE001 - a model fault asks the user; metered
        count_error("slot_fill", type(exc).__name__)
        logger.warning("slot fill model call failed (tenant %s): %s", tenant_id, exc)
        return {}, [s.name for s in specs]
    accepted, refused = validate(specs, outcome.data, text)
    if accepted and not output_allowed(text, accepted, conn=conn, surface=surface,
                                       tenant_id=tenant_id, turn_id=turn_id):
        accepted, refused = {}, refused + list(accepted)
    for _ in accepted:
        count(INTENT_SLOT_FILL, source="model", outcome="filled")
    for _ in refused:
        count(INTENT_SLOT_FILL, source="model", outcome="refused")
    return accepted, refused


__all__ = ["FEATURE", "TOOL_NAME", "grounded", "model_fill", "output_allowed", "tool_schema",
           "validate"]
