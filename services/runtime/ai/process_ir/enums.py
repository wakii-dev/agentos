"""Closed vocabularies shared by the Process-IR compose v2 modules (spec teach-compose-v2).

One home for the enums T-4 (extract), T-5 (assemble/validate/governance) and T-6 (compile)
all need, so no module re-types a string the others match on:

* :class:`PendingReason` — why a node stays ``pending`` (D-6).
* :class:`ApprovalIntent` — the approval-extraction intent enum; only ``approve`` is kept (D-9).
* :data:`TRANSFORM_NORMALIZERS` / :data:`KEY_NORMALIZERS` — the executor's normalizer tables,
  IMPORTED (never re-typed): the transform ``normalize`` rule's canonical ops and the
  ``merge``/``reconcile`` ``key_normalize`` names (D-3 enum injection, D-8 normalizer check).
* Metric label vocabularies (D-14, D-28) — every label value is a member of a closed set
  here, so metric cardinality is bounded by construction and never carries user text.
* :data:`IR_VERSION` / :data:`READABLE_IR_VERSIONS` — the Process IR shape version (D-29).
* Teaching-loop vocabularies (D-22, D-25, D-26, D-28, D-29) — the SAME values as the enums of
  ``contracts/schemas/process-ir.schema.json`` (``ProcessIrSkill*``) and
  ``teach-skill-loop.schema.json`` (``TeachSkillLoop*``); a drift goes red in
  ``test_teach_skill_loop_schema.py``.
* Long-lesson vocabularies (D-32…D-36): routing, grounding, context call kinds/parts and the
  named refusals — label sets of the D-33…D-36 metrics, same rule.

Pure data, no I/O, no LLM.
"""
from __future__ import annotations

from enum import StrEnum

from services.runtime.operations._key_normalize import KEY_NORMALIZERS

from .._intake_normalize_rules import _CAST_OP, _NORMALIZE_OP_ALIASES


#: Shape version every writer emits (IR 2.1 = ``letter`` + ``review`` on skill elements, D-29).
IR_VERSION = "2.1"
#: Versions a reader accepts; a 2.0 document is upgraded deterministically
#: (:func:`.assemble.upgrade_ir`), never rejected.
READABLE_IR_VERSIONS: frozenset[str] = frozenset({"2.0", IR_VERSION})


class PendingReason(StrEnum):
    """Why an IR element compiled to a ``pending`` node instead of a real one (D-6)."""

    RULE_NOT_EXPRESSIBLE = "rule_not_expressible"
    RULE_NEEDS_VALUES = "rule_needs_values"
    SCHEMA_INVALID = "schema_invalid"
    EVIDENCE_MISSING = "evidence_missing"
    RULE_NO_EFFECT = "rule_no_effect"
    COLUMN_MISSING = "column_missing"
    BUSINESS_CHECK_FAILED = "business_check_failed"
    #: The extraction grounded no source, step or output at all — the draft would be an
    #: empty graph; it carries ONE blocking question asking for the steps instead (fail-loud /
    #: degrade-to-resolvable, never a silent empty draft).
    NOTHING_EXTRACTED = "nothing_extracted"
    #: A source has no uploaded sample bound to it and the upload records cannot decide which
    #: file it is (D-F15-1) — the question names the uploaded files; never bound by order.
    SAMPLE_UNBOUND = "sample_unbound"
    #: A value leaf an LLM wrote (Rule IR literal, tolerance, amount, date, param default,
    #: recipient, channel, output file name) that no teacher turn of this skill nor a sample
    #: cell grounds (D-34, R-32): reverted / nulled and asked — never stored silently.
    IR_FIELD_UNGROUNDED = "ir_field_ungrounded"
    #: The executor failed on the sample for a reason no other value names (k9b K4): the
    #: question quotes the executor's own message — never a guessed label.
    EXECUTOR_ERROR = "executor_error"


#: The ``kind``/``status`` value of a pending node (D-6 shape).
PENDING = "pending"


class ApprovalIntent(StrEnum):
    """Intent the approval extraction call must classify a sentence into (D-9)."""

    APPROVE = "approve"
    NOTIFY = "notify"
    OUTPUT = "output"
    NONE = "none"


#: Only these intents become an ``Approval`` element (D-9: "chỉ approve giữ").
KEPT_APPROVAL_INTENTS: frozenset[ApprovalIntent] = frozenset({ApprovalIntent.APPROVE})

#: Canonical ops the transform ``normalize`` rule runs (``transform._normalize_series``),
#: derived from the ONE canonical alias table — order-preserving, de-duplicated, minus the
#: ``number`` token (a ``cast``, not a normalize op). Injected as the Rule IR
#: ``Normalize.normalizer`` enum (D-3).
TRANSFORM_NORMALIZERS: tuple[str, ...] = tuple(
    dict.fromkeys(v for v in _NORMALIZE_OP_ALIASES.values() if v != _CAST_OP)
)

#: A key-normalizer name a Rule IR ``normalize`` step may carry because the executor runs it
#: as the SAME operation under a transform token (``_key_normalize``: ``lstrip_zeros`` is the
#: alias of ``strip_leading_zeros``). The ONE alias table the compiler (D-6) and the D-8
#: normalizer check both resolve through.
KEY_NORMALIZER_AS_TRANSFORM: dict[str, str] = {"strip_leading_zeros": "lstrip_zeros"}


def transform_normalizer(name: str) -> str | None:
    """The transform ``normalize`` token ``name`` runs as, or ``None`` when it has none."""
    if name in TRANSFORM_NORMALIZERS:
        return name
    return KEY_NORMALIZER_AS_TRANSFORM.get(name)


class IrElement(StrEnum):
    """IR element kinds extracted one call each (R-3) — the ``element`` metric label and
    the ``teach_ir.<element>`` ``ai_invocations`` feature suffix (R-12, D-14)."""

    SOURCE = "source"
    STEP = "step"
    RULE = "rule"
    OUTPUT = "output"
    NOTIFICATION = "notification"
    APPROVAL = "approval"
    PARAM = "param"


class StepKind(StrEnum):
    """``Step.kind`` of the Process IR (D-2)."""

    CLEAN = "clean"
    MERGE_CONCAT = "merge_concat"
    JOIN = "join"
    AGGREGATE = "aggregate"
    RECONCILE = "reconcile"


class RuleStepKind(StrEnum):
    """Row steps of the closed Rule IR (D-3, R-2)."""

    KEEP_ROWS = "keep_rows"
    DROP_ROWS = "drop_rows"
    SELECT_COLUMNS = "select_columns"
    RENAME = "rename"
    DERIVE = "derive"
    NORMALIZE = "normalize"
    DEDUPE = "dedupe"
    AGGREGATE = "aggregate"


class ExtractOutcome(StrEnum):
    """``outcome`` label of ``agentos_teach_ir_extract_total`` (D-14)."""

    VALID = "valid"
    REPAIRED = "repaired"
    QUESTION = "question"
    ERROR = "error"


class ConsensusResult(StrEnum):
    """``result`` label of ``agentos_teach_ir_consensus_total`` (D-14)."""

    AGREED = "agreed"
    SPLIT = "split"


class RuleCompileResult(StrEnum):
    """``result`` label of ``agentos_teach_ir_rule_compile_total`` (D-14)."""

    COMPILED = "compiled"
    REFUSED = "refused"


class DryrunResult(StrEnum):
    """``result`` label of ``agentos_teach_ir_dryrun_total`` (D-14)."""

    PASS = "pass"
    FAIL = "fail"
    NO_ROWS = "no_rows"


#: ``node_kind`` label values of the rule-compile counter: a Rule IR row step or an IR step.
COMPILE_NODE_KINDS: frozenset[str] = frozenset(
    {k.value for k in RuleStepKind} | {k.value for k in StepKind}
)


# ── teaching loop (spec teach-compose-v2 R-17…R-27, D-21…D-29) ───────────────────────────


class SkillState(StrEnum):
    """``review.state`` of a skill element (D-22) — ``ProcessIrSkillState``."""

    PROPOSED = "proposed"
    TESTING = "testing"
    LOCKED = "locked"


class SkillStaleReason(StrEnum):
    """Why a locked skill went back to ``proposed`` (D-22) — ``ProcessIrSkillStaleReason``."""

    UNLOCKED = "unlocked"
    UPSTREAM_CHANGED = "upstream_changed"
    WIRING_CHANGED = "wiring_changed"


class SkillKind(StrEnum):
    """What a skill is (D-21) — ``TeachSkillLoopSkillKind`` and the ``step_kind`` label of
    ``agentos_teach_skill_corrections``. A Step skill carries its :class:`StepKind`."""

    SOURCE = "source"
    CLEAN = StepKind.CLEAN.value
    MERGE_CONCAT = StepKind.MERGE_CONCAT.value
    JOIN = StepKind.JOIN.value
    AGGREGATE = StepKind.AGGREGATE.value
    RECONCILE = StepKind.RECONCILE.value
    OUTPUT = "output"
    NOTIFICATION = "notification"


#: IR sections whose elements are skills (D-21: Param and Approval are not), in compile order.
SKILL_SECTIONS: tuple[str, ...] = ("sources", "steps", "outputs", "notifications")


class LoopPhase(StrEnum):
    """Session phase of the teaching loop (D-22) — ``TeachSkillLoopPhase``."""

    PLAN = "plan"
    SKILLS = "skills"
    WIRING = "wiring"
    EXAM = "exam"
    READY = "ready"


class SkillTransitionCause(StrEnum):
    """``cause`` label of ``agentos_teach_skill_transition_total`` (D-28)."""

    TEST = "test"
    CONFIRM = "confirm"
    CORRECTION = "correction"
    UNLOCK = "unlock"
    UPSTREAM_CHANGED = "upstream_changed"
    WIRING = "wiring"


class SkillTestResult(StrEnum):
    """Result of one skill test (R-18/R-19) — ``TeachSkillLoopTestResult`` and the ``result``
    label of ``agentos_teach_skill_test_total`` (D-28)."""

    PASS = "pass"
    FAIL = "fail"
    NO_ROWS = "no_rows"
    PENDING = "pending"
    NO_EFFECT = "no_effect"
    EXPLAIN_MISMATCH = "explain_mismatch"


class RowOutcome(StrEnum):
    """Per-row outcome of a skill test (R-18) — ``TeachSkillLoopRowOutcome``. The four
    reconcile values are the executor's own ``_match`` values (``operations/reconcile.py``)."""

    KEPT = "kept"
    DROPPED = "dropped"
    CHANGED = "changed"
    ADDED = "added"
    MATCH = "match"
    MISMATCH = "mismatch"
    MISSING_LEFT = "missing_left"
    MISSING_RIGHT = "missing_right"


class WiringSource(StrEnum):
    """Who produced a wiring proposal (D-26) — ``TeachSkillLoopWiringSource`` and the
    ``source`` label of ``agentos_teach_wiring_parse_total`` (D-28)."""

    GRAMMAR = "grammar"
    LLM = "llm"
    TIM = "tim"


class WiringOutcome(StrEnum):
    """``outcome`` label of ``agentos_teach_wiring_parse_total`` (D-28)."""

    APPLIED = "applied"
    PROPOSED = "proposed"
    REJECTED = "rejected"
    UNPARSED = "unparsed"


class WiringCheckCode(StrEnum):
    """The deterministic wiring checks of R-22 — ``TeachSkillLoopWiringCheckCode``."""

    NO_CYCLE = "no_cycle"
    COLUMNS_AVAILABLE = "columns_available"
    JOIN_KEYS_PRESENT = "join_keys_present"
    RECONCILE_SIDES = "reconcile_sides"
    REACHES_OUTPUT = "reaches_output"
    APPROVAL_TARGET = "approval_target"


class ExamVerdict(StrEnum):
    """Final exam verdict (R-23) — ``TeachSkillLoopExamVerdict`` and the ``result`` label of
    ``agentos_teach_exam_total`` (D-28)."""

    PASS = "pass"
    FAIL = "fail"
    KEY_ERROR = "key_error"


class IrEditOp(StrEnum):
    """``IrEdit.op`` (D-25) — ``TeachSkillLoopIrEditOp``."""

    REPLACE_ELEMENT = "replace_element"
    ADD_ELEMENT = "add_element"
    REMOVE_ELEMENT = "remove_element"
    SET_INPUTS = "set_inputs"
    SET_NAME = "set_name"
    LOCK = "lock"
    UNLOCK = "unlock"
    INVALIDATE = "invalidate"


class IrEditSource(StrEnum):
    """``IrEdit.source`` provenance (D-25) — ``TeachSkillLoopIrEditSource``."""

    TEACHER_TURN = "teacher_turn"
    WIRING_GRAMMAR = "wiring_grammar"
    WIRING_LLM_CONFIRMED = "wiring_llm_confirmed"
    TIM_PROPOSAL = "tim_proposal"
    UPSTREAM_CHANGE = "upstream_change"
    RUNTIME_ADAPTATION = "runtime_adaptation"


# ── long lesson + context (spec teach-compose-v2 R-28…R-34, D-32…D-36) ─────────────────


#: ``loop.lesson_schema`` — shape version of ``team_sessions.data.process_ir.loop`` (D-32).
LESSON_SCHEMA = "1"


class RouteKind(StrEnum):
    """How a teacher turn was routed (D-36) — ``TeachSkillLoopRouteKind`` and the ``route``
    label of ``agentos_teach_route_total``. ``general``/``ambiguous`` turns are context for
    no skill (AD-SPEC4-4)."""

    CURSOR = "cursor"
    EXPLICIT = "explicit"
    CLASSIFIER_CONFIRMED = "classifier_confirmed"
    WIRING = "wiring"
    GENERAL = "general"
    AMBIGUOUS = "ambiguous"


class LeafKind(StrEnum):
    """Class of an IR leaf for the per-field grounding gate (D-34) — ``TeachSkillLoopLeafKind``
    and the ``leaf`` label of ``agentos_teach_ungrounded_field_total``."""

    VALUE = "value"
    REF = "ref"
    STRUCTURE = "structure"


class GroundingBy(StrEnum):
    """What grounds one leaf (D-34) — ``TeachSkillLoopGroundingBy``."""

    TURN = "turn"
    CELL = "cell"
    ENUM = "enum"
    SCHEMA = "schema"


class GroundingAudit(StrEnum):
    """Where :func:`field_grounding.audit` runs (D-34): leaving the plan phase, and before the
    exam. With :class:`IrEditSource` (per-edit checks) it forms the ``source`` label of
    ``agentos_teach_ungrounded_field_total``."""

    PLAN_EXIT = "plan_exit"
    EXAM = "exam"


#: ``source`` label values of ``agentos_teach_ungrounded_field_total``.
UNGROUNDED_SOURCES: frozenset[str] = frozenset(
    {s.value for s in IrEditSource} | {a.value for a in GroundingAudit}
)


class ContextCallKind(StrEnum):
    """Every kind of LLM call of a v3 session, each with its own input budget and output cap
    (D-33, budgets owned by ``process_ir/context.py``) — the ``kind`` label of the
    ``agentos_teach_context_*`` metrics."""

    PLAN_ELEMENT = "plan_element"
    SKILL_CORRECT = "skill_correct"
    RULE_CORRECT = "rule_correct"
    SKILL_ADD = "skill_add"
    WIRING_FALLBACK = "wiring_fallback"
    ROUTE_CLASSIFY = "route_classify"


class ContextPart(StrEnum):
    """Optional parts of an assembled context (D-33), named by what they hold — the ``part``
    label of ``agentos_teach_context_trimmed_total``. Members are listed in the spec's cut
    order O4 → O2 → O3 → O1 (the order itself is applied by ``context.py``)."""

    OTHER_SKILL_LINES = "other_skill_lines"        # O4 — one line per other skill
    SKILL_TURNS = "skill_turns"                    # O2 — older turns about this skill
    SAMPLE_ROWS = "sample_rows"                    # O3 — up to 3 sample rows
    NEIGHBOUR_SUMMARIES = "neighbour_summaries"    # O1 — adjacent skills' summaries


class LessonErrorCode(StrEnum):
    """Named refusals of the long-lesson harness (R-30…R-32) — ``TeachSkillLoopErrorCode``.
    ``LOCKED_ELEMENT_TOUCHED`` surfaces as HTTP 409 ``SKILL_LOCKED`` (D-29/D-35);
    ``IR_UNGROUNDED`` as HTTP 409; ``CONTEXT_BUDGET_EXCEEDED`` never reaches the model — it
    becomes a split-the-skill question (D-33)."""

    CONTEXT_BUDGET_EXCEEDED = "CONTEXT_BUDGET_EXCEEDED"
    LOCKED_ELEMENT_TOUCHED = "LOCKED_ELEMENT_TOUCHED"
    IR_UNGROUNDED = "IR_UNGROUNDED"


#: Inputs each ``ProcessIrStepKind`` reads, ``(min, max | None)`` — ONE table for the
#: validator's ``input_arity`` question AND the compiler's pending (k9 G2: the two tables had
#: drifted, a one-input ``merge_concat`` compiled pending with no question asked).
STEP_INPUT_ARITY: dict[str, tuple[int, int | None]] = {
    "clean": (1, 1), "aggregate": (1, 1), "join": (2, None), "reconcile": (2, 2),
    "merge_concat": (2, None)}


__all__ = [
    "ApprovalIntent",
    "COMPILE_NODE_KINDS",
    "ConsensusResult",
    "ContextCallKind",
    "ContextPart",
    "DryrunResult",
    "ExamVerdict",
    "ExtractOutcome",
    "GroundingAudit",
    "GroundingBy",
    "IR_VERSION",
    "IrEditOp",
    "IrEditSource",
    "IrElement",
    "KEPT_APPROVAL_INTENTS",
    "KEY_NORMALIZER_AS_TRANSFORM",
    "KEY_NORMALIZERS",
    "LeafKind",
    "LESSON_SCHEMA",
    "LessonErrorCode",
    "LoopPhase",
    "PENDING",
    "PendingReason",
    "READABLE_IR_VERSIONS",
    "RouteKind",
    "RowOutcome",
    "RuleCompileResult",
    "RuleStepKind",
    "SKILL_SECTIONS",
    "SkillKind",
    "SkillStaleReason",
    "SkillState",
    "SkillTestResult",
    "SkillTransitionCause",
    "STEP_INPUT_ARITY",
    "StepKind",
    "transform_normalizer",
    "TRANSFORM_NORMALIZERS",
    "UNGROUNDED_SOURCES",
    "WiringCheckCode",
    "WiringOutcome",
    "WiringSource",
]
