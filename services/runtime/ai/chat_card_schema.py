"""``chat_card`` — the CLOSED union every Cowork turn renders (G-16).

Harness component: **Validation**. This module owns the SCHEMA TEXT of the nine
cards in the Golden-2 plan §2.3 (``docs/_handoff/v3-golden2-leave.md``) plus
``run_result`` (spec teach-recorded-workflow-e2e D-12) and nothing else: no I/O, no DB, no model. It is the single source both sides of the
boundary read —

  * the server validates every card before it reaches the wire
    (:func:`validate_card`, called by :mod:`services.runtime.ai.chat_cards`), so a
    malformed card fails LOUD in the API instead of silently rendering as nothing
    in the client;
  * the client's generated types come from :func:`chat_card_schema` exported to
    ``contracts/schemas/chat_card.schema.json`` (INTEGRATION REQUEST — the
    ``contracts/`` tree belongs to the integration stage).

Why a hand-rolled validator next to a JSON Schema: the schema is the CONTRACT
(published, code-generated from), while :func:`validate_card` is the runtime
guard on a per-frame hot path, so it stays dependency-free and allocation-light.
They cannot drift — the validator is DERIVED from the same ``_CARDS`` table, and
``services/tests/test_chat_cards_schema.py`` re-validates every built card with
the real ``jsonschema`` library against :func:`chat_card_schema`, so a difference
between the two is a failing test rather than a production surprise.

Closed on purpose (``additionalProperties: false`` + a closed ``card`` enum): a
client that meets an unknown ``card`` must skip that card and still render the
text (plan §2.2 invariant 3), which only works if "unknown" is detectable.
Adding a field here means changing the contract on BOTH sides in the same task
(rules.md §8.5 / §13.1.4).
"""
from __future__ import annotations

from typing import Any, Mapping

# ── card kinds ───────────────────────────────────────────────────────────────
CARD_THINKING = "thinking"
CARD_CITATION = "citation"
CARD_CLARIFY = "clarify"
CARD_NEXT_STEPS = "next_steps"
CARD_FORM = "form"
CARD_CONFIRM = "confirm"
CARD_RUN_STATUS = "run_status"
CARD_APPROVAL = "approval"
CARD_HELD = "held"
#: End-of-run summary (spec teach-recorded-workflow-e2e D-12 / R-14): deterministic numbers
#: + an optional narrative that is shown only when the verifier and ``check_output``
#: passed (``narrative_status = verified``) — the ``run_summaries`` row, pushed to chat.
CARD_RUN_RESULT = "run_result"

#: Every card the union admits, in plan §2.3 order.
CARD_KINDS: tuple[str, ...] = (
    CARD_THINKING, CARD_CITATION, CARD_CLARIFY, CARD_NEXT_STEPS, CARD_FORM,
    CARD_CONFIRM, CARD_RUN_STATUS, CARD_APPROVAL, CARD_HELD, CARD_RUN_RESULT,
)

# ── bounded vocabularies (every enum in the union lives HERE) ────────────────
#: Why the turn is asking instead of acting. Mirrors the gateway's clarify
#: reasons (``intent/gateway.py``: ``tier_unavailable`` / ``low_confidence`` /
#: ``missing_params``) plus ``ambiguous`` for a tie the router reports.
CLARIFY_REASONS: tuple[str, ...] = (
    "ambiguous", "low_confidence", "missing_params", "tier_unavailable",
)
#: The router's INTERNAL clarify reasons (``intent/gateway.py``, ``stage_a_decide``,
#: ``stage_b``) → the card's user-facing vocabulary above. The internal reason stays on
#: the ``intent_event`` audit row; the card only says WHY it asks. One table, so a new
#: router reason fails loud here (and in ``test_chat_cards_schema``) instead of crashing
#: every clarify turn on both doors (E2E-3: ``effectful_margin`` → CardSchemaError).
CLARIFY_REASON_OF: dict[str, str] = {
    "ambiguous": "ambiguous", "low_confidence": "low_confidence",
    "missing_params": "missing_params", "tier_unavailable": "tier_unavailable",
    "near_duplicate": "ambiguous", "effectful_margin": "ambiguous",
    "mood_teach": "ambiguous", "stage_b_none": "low_confidence",
    "stage_b_low": "low_confidence",
}


def card_clarify_reason(reason: str) -> str:
    """The card reason for a router clarify reason — unknown ⇒ :class:`CardSchemaError`."""
    try:
        return CLARIFY_REASON_OF[str(reason)]
    except KeyError:
        raise CardSchemaError(f"clarify.reason: router reason {reason!r} has no card "
                              f"reason (add it to CLARIFY_REASON_OF)") from None
#: A next step is either a chip the client posts back or a link it opens.
NEXT_STEP_KINDS: tuple[str, ...] = ("chip", "link")
#: ``run_status.phase`` is ``runs.status`` VERBATIM — the same eight values the
#: ``chk_runs_status`` CHECK admits (``migrations/_status_vocab.py``). A phase the
#: DB cannot hold would be a card about a run that cannot exist.
RUN_PHASES: tuple[str, ...] = (
    "pending", "running", "awaiting_approval", "awaiting_login", "degraded",
    "succeeded", "failed", "cancelled",
)
#: Terminal phases — the turn's stream ends when the run reaches one.
TERMINAL_RUN_PHASES: frozenset[str] = frozenset(
    {"degraded", "succeeded", "failed", "cancelled"})
#: Non-terminal phases that still END the turn: the run has PARKED waiting for a
#: person, so the client reconnects to the run stream rather than holding HTTP
#: open. ``awaiting_approval`` waits for a manager; ``awaiting_login`` waits for
#: the person the run acts for to sign in (v3-teach-byot O-5). Keeping both in one
#: set is why a new park state cannot be left out of the relay's exit condition.
PARKED_RUN_PHASES: frozenset[str] = frozenset(
    {"awaiting_approval", "awaiting_login"})
#: ``approval.state`` — the subset of ``approvals.status`` a requester sees
#: (``withdrawn`` is an admin lifecycle value, never pushed to a chat card).
APPROVAL_STATES: tuple[str, ...] = ("pending", "approved", "rejected")
#: Where the "manager" came from, so an audit can answer "who decided who signs".
MANAGER_SOURCES: tuple[str, ...] = ("keycloak", "hrm", "user_override")
#: Form field types (plan §2.4). Deliberately small: a type the client cannot
#: render is worse than an advanced raw editor. ``number`` / ``datetime`` (spec
#: teach-recorded-workflow-e2e R-5) = the typed recording-parameter vocabulary
#: (``recording_params.PARAM_TYPES``), so a parameter typed once renders the same here.
FIELD_TYPES: tuple[str, ...] = (
    "text", "number", "integer", "date", "datetime", "enum", "boolean")
#: Where a field's prefilled value came from. ``derived`` = computed by CODE
#: (a date/number), ``user`` = the person typed it, ``default`` = the definition.
FIELD_SOURCES: tuple[str, ...] = ("derived", "user", "default")
#: ``confirm.effects`` — the plan's blast radius (``intent/plan.py``).
EFFECTS: tuple[str, ...] = ("read", "write", "irreversible_external")
#: Why text was withheld. ``verify_failed`` = the KB verifier could not prove the
#: answer; ``guard_blocked`` = the content guard refused; ``policy_denied`` = the
#: S5 gate denied the work. All three mean "the user gets copy, never the
#: unproven text" (rules.md §4.6).
HELD_REASONS: tuple[str, ...] = ("verify_failed", "guard_blocked", "policy_denied")
#: ``run_result.narrative_status`` = ``run_summaries.narrative_status`` VERBATIM
#: (``chk_run_summaries_narrative``): ``verified`` carries the narrative; ``held`` /
#: ``none`` carry ``narrative: null`` and the client shows the numbers only.
NARRATIVE_STATUSES: tuple[str, ...] = ("verified", "held", "none")

_STR = {"type": "string"}
_STR_OR_NULL = {"type": ["string", "null"]}
_INT_OR_NULL = {"type": ["integer", "null"]}
_NUM_OR_NULL = {"type": ["number", "null"]}


def _obj(properties: dict[str, Any], required: tuple[str, ...]) -> dict[str, Any]:
    return {"type": "object", "additionalProperties": False,
            "properties": properties, "required": list(required)}


def _enum(values: tuple[str, ...]) -> dict[str, Any]:
    return {"type": "string", "enum": list(values)}


_OPTION = _obj({"label": _STR, "title": _STR, "p": {"type": "number"}},
               ("label", "title", "p"))
_NEXT_OPTION = _obj({"id": _STR, "label": _STR, "kind": _enum(NEXT_STEP_KINDS)},
                    ("id", "label", "kind"))
_FIELD = _obj({
    "name": _STR, "type": _enum(FIELD_TYPES), "label": _STR,
    "required": {"type": "boolean"},
    "value": {"type": ["string", "number", "boolean", "null"]},
    "source": _enum(FIELD_SOURCES), "note": _STR_OR_NULL,
    "min": _NUM_OR_NULL, "max": _NUM_OR_NULL,
    "max_length": _INT_OR_NULL,
    "values": {"type": "array", "items": _STR},
}, ("name", "type", "label", "required", "value"))
_ROW = _obj({"label": _STR, "value": _STR}, ("label", "value"))
_NON_NEG = {"type": "integer", "minimum": 0}
#: ``run_result.numbers`` mirrors the OpenAPI ``RunSummary.numbers``: counts by name
#: (``match`` / ``mismatch`` / ``missing_left`` …) + the per-rule row impact.
_RULE_IMPACT = _obj({"rule_id": _STR, "label": _STR, "rows_before": _NON_NEG,
                     "rows_after": _NON_NEG}, ("rule_id", "label", "rows_before", "rows_after"))
_RUN_NUMBERS = _obj({"counts": {"type": "object", "additionalProperties": _NON_NEG},
                     "rules": {"type": "array", "items": _RULE_IMPACT}}, ("counts",))
#: A result file: ``artifact_id`` is opened through the permission-checked download route
#: ``GET /artifacts/{artifact_id}/download-url`` (never a public URL — spec D-12; the
#: storage key never reaches a client, review UI-9), as in ``RunSummary.artifacts``.
_RUN_ARTIFACT = _obj({"artifact_id": {"type": "integer", "minimum": 1}, "name": _STR},
                     ("artifact_id", "name"))

#: card kind → JSON Schema of that card. The ONE table everything derives from.
_CARDS: dict[str, dict[str, Any]] = {
    CARD_THINKING: _obj(
        {"card": _enum((CARD_THINKING,)), "text": _STR}, ("card", "text")),
    CARD_CITATION: _obj(
        {"card": _enum((CARD_CITATION,)), "doc_id": _STR, "title": _STR,
         "section": _STR, "url": _STR_OR_NULL},
        ("card", "doc_id", "title", "section", "url")),
    CARD_CLARIFY: _obj(
        {"card": _enum((CARD_CLARIFY,)), "turn_id": _STR,
         "reason": _enum(CLARIFY_REASONS), "question": _STR,
         "allow_free_text": {"type": "boolean"},
         "options": {"type": "array", "items": _OPTION}},
        ("card", "turn_id", "reason", "question", "allow_free_text", "options")),
    CARD_NEXT_STEPS: _obj(
        {"card": _enum((CARD_NEXT_STEPS,)),
         # The turn the chips belong to. The chip turn must post ``of_turn``
         # (plan §2.1), and on a plain answer turn NO other card carries a turn
         # id — without this the chip after "12 ngày phép" would be unclickable.
         # Optional (``null``) so a chip row with nothing to reply to is still
         # expressible, e.g. a pure ``link``.
         "turn_id": _STR_OR_NULL,
         "options": {"type": "array", "items": _NEXT_OPTION, "minItems": 1}},
        ("card", "options")),
    CARD_FORM: _obj(
        {"card": _enum((CARD_FORM,)), "form_id": _STR, "turn_id": _STR,
         "plan_hash": _STR, "title": _STR, "submit_label": _STR,
         "fields": {"type": "array", "items": _FIELD},
         "advanced": {"type": "array", "items": _FIELD}},
        ("card", "form_id", "turn_id", "plan_hash", "title", "submit_label",
         "fields", "advanced")),
    CARD_CONFIRM: _obj(
        {"card": _enum((CARD_CONFIRM,)), "turn_id": _STR, "plan_hash": _STR,
         "title": _STR, "effects": _enum(EFFECTS),
         "delegation_level": {"type": "string", "pattern": "^L[0-5]$"},
         "rows": {"type": "array", "items": _ROW},
         "confirm_label": _STR, "cancel_label": _STR},
        ("card", "turn_id", "plan_hash", "title", "effects",
         "delegation_level", "rows", "confirm_label", "cancel_label")),
    CARD_RUN_STATUS: _obj(
        {"card": _enum((CARD_RUN_STATUS,)), "run_id": _STR,
         "workflow_id": _STR, "phase": _enum(RUN_PHASES),
         "step_index": {"type": "integer", "minimum": 0},
         "steps_total": {"type": "integer", "minimum": 0},
         "step_id": _STR_OR_NULL, "status_text": _STR,
         "degraded_reason": _STR_OR_NULL,
         "artifacts": {"type": "array", "items": _STR}},
        ("card", "run_id", "workflow_id", "phase", "step_index", "steps_total",
         "step_id", "status_text", "degraded_reason", "artifacts")),
    CARD_APPROVAL: _obj(
        {"card": _enum((CARD_APPROVAL,)), "approval_id": _STR, "run_id": _STR,
         "state": _enum(APPROVAL_STATES), "approver_role": _STR,
         "approver_display": _STR, "manager_source": _enum(MANAGER_SOURCES),
         "requested_at": _STR, "decided_by": _STR_OR_NULL,
         "decided_at": _STR_OR_NULL, "comment": _STR_OR_NULL},
        ("card", "approval_id", "run_id", "state", "approver_role",
         "approver_display", "manager_source", "requested_at", "decided_by",
         "decided_at", "comment")),
    CARD_HELD: _obj(
        {"card": _enum((CARD_HELD,)), "reason": _enum(HELD_REASONS),
         "text": _STR}, ("card", "reason", "text")),
    CARD_RUN_RESULT: _obj(
        {"card": _enum((CARD_RUN_RESULT,)), "run_id": _STR, "numbers": _RUN_NUMBERS,
         "narrative": _STR_OR_NULL, "narrative_status": _enum(NARRATIVE_STATUSES),
         "artifacts": {"type": "array", "items": _RUN_ARTIFACT}},
        ("card", "run_id", "numbers", "narrative", "narrative_status", "artifacts")),
}
# Unverified text never reaches the wire (rules §4.6): only ``verified`` may carry a
# narrative. A cross-field rule, so it is ENFORCED by ``validate_card`` (every card
# leaves the server through it) and only DESCRIBED in the published schema. JSON Schema
# ``if/then`` breaks the Rust generator (typify: "if/then/else schemas are not
# supported") and two exclusive ``run_result`` branches rename every generated ChatCard
# type (``ChatCardPhase`` → ``ChatCardVariant6Phase``) — S1-I, spec D-19.
_CARDS[CARD_RUN_RESULT]["properties"]["narrative"] = {
    **_STR_OR_NULL,
    "description": "Non-null ONLY when narrative_status is 'verified' (held/none text "
                   "is never shipped; enforced server-side by validate_card)."}


class CardSchemaError(ValueError):
    """A card that does not satisfy the union (fail-loud, never shipped)."""


def card_schema(card: str) -> dict[str, Any]:
    """The schema of ONE card kind. Raises for an unknown kind."""
    try:
        return _CARDS[card]
    except KeyError as exc:
        raise CardSchemaError(
            f"unknown chat card {card!r}; the union is {list(CARD_KINDS)}"
        ) from exc


def chat_card_schema() -> dict[str, Any]:
    """The whole union as a draft 2020-12 schema (the published contract).

    ``$id`` / ``title`` follow the contracts convention the bundler enforces
    (``scripts/contracts/bundle.mjs``): a kebab-case file name whose PascalCase
    form is the generated type name in all three languages — hence
    ``chat-card.schema.json`` → ``ChatCard``. Keeping them aligned is what lets a
    reader of the generated client find the contract file it came from.
    """
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://agentos.frt/contracts/chat-card.schema.json",
        "title": "ChatCard",
        "description": "A card rendered by a conversational surface (Cowork). "
                       "Closed union: an unknown card is skipped by the client.",
        "oneOf": [card_schema(kind) for kind in CARD_KINDS],
    }


def _type_ok(value: Any, spec: Any) -> bool:
    """``value`` matches the schema's ``type`` (scalar or list form)."""
    names = spec if isinstance(spec, list) else [spec]
    for name in names:
        if name == "null" and value is None:
            return True
        if name == "string" and isinstance(value, str):
            return True
        # bool is a subclass of int — check it FIRST, or True passes as integer.
        if name == "boolean" and isinstance(value, bool):
            return True
        if name == "integer" and isinstance(value, int) and not isinstance(value, bool):
            return True
        if name == "number" and isinstance(value, (int, float)) \
                and not isinstance(value, bool):
            return True
        if name == "array" and isinstance(value, list):
            return True
        if name == "object" and isinstance(value, dict):
            return True
    return False


def _check(value: Any, spec: dict[str, Any], path: str) -> None:
    if "enum" in spec and value not in spec["enum"]:
        raise CardSchemaError(f"{path}: {value!r} not in {spec['enum']}")
    if "type" in spec and not _type_ok(value, spec["type"]):
        raise CardSchemaError(f"{path}: {value!r} is not {spec['type']}")
    if spec.get("type") == "object" or "properties" in spec:
        _check_object(value, spec, path)
        return
    if spec.get("type") == "array":
        items = spec.get("items")
        if spec.get("minItems") and len(value) < int(spec["minItems"]):
            raise CardSchemaError(
                f"{path}: needs at least {spec['minItems']} item(s)")
        if isinstance(items, dict):
            for index, item in enumerate(value):
                _check(item, items, f"{path}[{index}]")
    if spec.get("pattern") and isinstance(value, str):
        import re

        if not re.match(spec["pattern"], value):
            raise CardSchemaError(
                f"{path}: {value!r} does not match {spec['pattern']}")
    if "minimum" in spec and isinstance(value, (int, float)) \
            and value < spec["minimum"]:
        raise CardSchemaError(f"{path}: {value!r} < {spec['minimum']}")


def _check_object(value: Any, spec: dict[str, Any], path: str) -> None:
    if not isinstance(value, dict):
        raise CardSchemaError(f"{path}: expected an object, got {type(value).__name__}")
    properties: dict[str, Any] = spec.get("properties") or {}
    missing = [key for key in spec.get("required") or () if key not in value]
    if missing:
        raise CardSchemaError(f"{path}: missing required field(s) {missing}")
    if spec.get("additionalProperties") is False:
        extra = [key for key in value if key not in properties]
        if extra:
            raise CardSchemaError(
                f"{path}: unknown field(s) {extra} — the card union is CLOSED; "
                "add it to chat_card_schema and to the client in the same change")
    for key, child in properties.items():
        if key in value:
            _check(value[key], child, f"{path}.{key}" if path else key)


def validate_card(card: Mapping[str, Any]) -> dict[str, Any]:
    """Validate one card against the union; returns it as a plain ``dict``.

    Fail-loud by design (rules.md §0 invariant 4): a card that does not satisfy
    the contract is a BUG on the server side, and shipping it would render as a
    silently missing chip/form — the user would see a turn that lost a step.
    """
    if not isinstance(card, Mapping):
        raise CardSchemaError(f"a chat card must be an object, got {type(card).__name__}")
    kind = card.get("card")
    if not isinstance(kind, str):
        raise CardSchemaError("a chat card must carry a string 'card' field")
    _check_object(dict(card), card_schema(kind), kind)
    if (kind == CARD_RUN_RESULT and card.get("narrative") is not None
            and card.get("narrative_status") != "verified"):
        raise CardSchemaError(
            "run_result: a narrative rides only with narrative_status 'verified' — "
            "held/none text is never shipped (rules §4.6)")
    return dict(card)


__all__ = [
    "APPROVAL_STATES", "CARD_APPROVAL", "CARD_CITATION", "CARD_CLARIFY",
    "CARD_CONFIRM", "CARD_FORM", "CARD_HELD", "CARD_KINDS", "CARD_NEXT_STEPS",
    "CARD_RUN_RESULT", "CARD_RUN_STATUS", "CARD_THINKING", "CLARIFY_REASONS", "CLARIFY_REASON_OF",
    "CardSchemaError", "card_clarify_reason",
    "EFFECTS", "FIELD_SOURCES", "FIELD_TYPES", "HELD_REASONS",
    "MANAGER_SOURCES", "NARRATIVE_STATUSES", "NEXT_STEP_KINDS", "PARKED_RUN_PHASES", "RUN_PHASES",
    "TERMINAL_RUN_PHASES",
    "card_schema", "chat_card_schema", "validate_card",
]
