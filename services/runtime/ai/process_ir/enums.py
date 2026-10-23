"""Closed vocabularies shared by the Process-IR compose v2 modules (spec teach-compose-v2).

One home for the enums T-4 (extract), T-5 (assemble/validate/governance) and T-6 (compile)
all need, so no module re-types a string the others match on:

* :class:`PendingReason` — why a node stays ``pending`` (D-6).
* :class:`ApprovalIntent` — the approval-extraction intent enum; only ``approve`` is kept (D-9).
* :data:`TRANSFORM_NORMALIZERS` / :data:`KEY_NORMALIZERS` — the executor's normalizer tables,
  IMPORTED (never re-typed): the transform ``normalize`` rule's canonical ops and the
  ``merge``/``reconcile`` ``key_normalize`` names (D-3 enum injection, D-8 normalizer check).
* Metric label vocabularies (D-14) — every label value is a member of a closed set here, so
  metric cardinality is bounded by construction and never carries user text.

Pure data, no I/O, no LLM.
"""
from __future__ import annotations

from enum import StrEnum

from services.runtime.operations._key_normalize import KEY_NORMALIZERS

from .._intake_normalize_rules import _CAST_OP, _NORMALIZE_OP_ALIASES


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


__all__ = [
    "COMPILE_NODE_KINDS",
    "KEPT_APPROVAL_INTENTS",
    "KEY_NORMALIZERS",
    "KEY_NORMALIZER_AS_TRANSFORM",
    "PENDING",
    "TRANSFORM_NORMALIZERS",
    "ApprovalIntent",
    "ConsensusResult",
    "DryrunResult",
    "ExtractOutcome",
    "IrElement",
    "PendingReason",
    "RuleCompileResult",
    "RuleStepKind",
    "StepKind",
    "transform_normalizer",
]
