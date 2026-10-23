"""Prometheus metrics for the Process-IR compose v2 (spec teach-compose-v2 R-12, D-14) and its
teaching loop (R-27, D-28).

Registered on the default ``prometheus_client`` registry at import — the same registry the
API and worker ``/metrics`` endpoints serve (as :mod:`services.runtime.ai.metrics`). Every
label is a member of a closed enum in :mod:`.enums`; the ``record_*`` helpers REJECT an
unknown value (warning, no new series) so cardinality is bounded by construction and a
label never carries user text, a tenant id or a column name. Telemetry never breaks the
compose flow: a registry failure is logged, not raised.
"""
from __future__ import annotations

import logging
from enum import StrEnum

from prometheus_client import Counter, Histogram

from .enums import (
    COMPILE_NODE_KINDS,
    ConsensusResult,
    DryrunResult,
    ExtractOutcome,
    IrElement,
    ExamVerdict,
    PendingReason,
    RuleCompileResult,
    SkillKind,
    SkillState,
    SkillTestResult,
    SkillTransitionCause,
    WiringOutcome,
    WiringSource,
)

logger = logging.getLogger("agentos.runtime.ai.process_ir.metrics")

IR_EXTRACT = Counter(
    "agentos_teach_ir_extract_total",
    "Process-IR per-element extraction calls by outcome (valid|repaired|question|error)",
    ["element", "outcome"],
)
IR_EXTRACT_SECONDS = Histogram(
    "agentos_teach_ir_extract_seconds",
    "Process-IR per-element extraction latency (one LLM call incl. repair)",
    ["element"],
    buckets=[0.5, 1, 2, 5, 10, 20, 30, 60],
)
IR_CONSENSUS = Counter(
    "agentos_teach_ir_consensus_total",
    "Process-IR k-sample consensus outcomes per element (agreed|split)",
    ["element", "result"],
)
IR_PENDING = Counter(
    "agentos_teach_ir_pending_total",
    "Process-IR pending nodes emitted, by D-6 reason",
    ["reason"],
)
IR_RULE_COMPILE = Counter(
    "agentos_teach_ir_rule_compile_total",
    "Process-IR rule/step compilations by node kind (compiled|refused)",
    ["node_kind", "result"],
)
IR_DRYRUN = Counter(
    "agentos_teach_ir_dryrun_total",
    "Process-IR per-node dry-run results (pass|fail|no_rows)",
    ["result"],
)

# ── teaching loop (D-28) ─────────────────────────────────────────────────────────────────
SKILL_TRANSITION = Counter(
    "agentos_teach_skill_transition_total",
    "Teaching-loop skill state transitions (proposed|testing|locked) by cause",
    ["from", "to", "cause"],
)
SKILL_TEST = Counter(
    "agentos_teach_skill_test_total",
    "Teaching-loop skill tests by result (pass|fail|no_rows|pending|no_effect|explain_mismatch)",
    ["result"],
)
#: Bucket edges cover the D-25 cap (≤ 3 corrections per skill; a 4th is a recorded gap).
SKILL_CORRECTIONS = Histogram(
    "agentos_teach_skill_corrections",
    "Teacher corrections a skill needed before it was locked, by skill kind",
    ["step_kind"],
    buckets=[0, 1, 2, 3, 4],
)
WIRING_PARSE = Counter(
    "agentos_teach_wiring_parse_total",
    "Teaching-loop wiring parses by source (grammar|llm|tim) and outcome",
    ["source", "outcome"],
)
EXAM = Counter(
    "agentos_teach_exam_total",
    "Teaching-loop final exams by result (pass|fail|key_error)",
    ["result"],
)


def _value(raw: object, allowed: type[StrEnum] | frozenset[str]) -> str | None:
    """``raw`` as a label string when it belongs to ``allowed``; ``None`` otherwise."""
    text = raw.value if isinstance(raw, StrEnum) else raw
    if not isinstance(text, str):
        return None
    if isinstance(allowed, frozenset):
        return text if text in allowed else None
    return text if text in allowed._value2member_map_ else None


def _labels(metric: str, **pairs: tuple[object, type[StrEnum] | frozenset[str]]) -> dict | None:
    out: dict[str, str] = {}
    for name, (raw, allowed) in pairs.items():
        value = _value(raw, allowed)
        if value is None:
            logger.warning("%s metric rejected unknown %s label: %r", metric, name, raw)
            return None
        out[name] = value
    return out


def _safe(metric: str, action) -> None:
    try:
        action()
    except Exception as exc:  # noqa: BLE001 - telemetry must never break compose
        logger.warning("%s metric write failed: %s", metric, exc)


def record_extract(element: object, outcome: object) -> None:
    """Count one per-element extraction with its final outcome."""
    labels = _labels("teach_ir_extract", element=(element, IrElement),
                     outcome=(outcome, ExtractOutcome))
    if labels is not None:
        _safe("teach_ir_extract", lambda: IR_EXTRACT.labels(**labels).inc())


def observe_extract_seconds(element: object, seconds: float) -> None:
    """Observe one per-element extraction's wall-clock latency."""
    labels = _labels("teach_ir_extract_seconds", element=(element, IrElement))
    if labels is not None:
        _safe("teach_ir_extract_seconds",
              lambda: IR_EXTRACT_SECONDS.labels(**labels).observe(float(seconds)))


def record_consensus(element: object, result: object) -> None:
    """Count one k-sample consensus decision for an element."""
    labels = _labels("teach_ir_consensus", element=(element, IrElement),
                     result=(result, ConsensusResult))
    if labels is not None:
        _safe("teach_ir_consensus", lambda: IR_CONSENSUS.labels(**labels).inc())


def record_pending(reason: object) -> None:
    """Count one pending node by its D-6 reason."""
    labels = _labels("teach_ir_pending", reason=(reason, PendingReason))
    if labels is not None:
        _safe("teach_ir_pending", lambda: IR_PENDING.labels(**labels).inc())


def record_rule_compile(node_kind: object, result: object) -> None:
    """Count one rule-step / IR-step compilation (compiled or refused)."""
    labels = _labels("teach_ir_rule_compile", node_kind=(node_kind, COMPILE_NODE_KINDS),
                     result=(result, RuleCompileResult))
    if labels is not None:
        _safe("teach_ir_rule_compile", lambda: IR_RULE_COMPILE.labels(**labels).inc())


def record_dryrun(result: object) -> None:
    """Count one node dry-run result."""
    labels = _labels("teach_ir_dryrun", result=(result, DryrunResult))
    if labels is not None:
        _safe("teach_ir_dryrun", lambda: IR_DRYRUN.labels(**labels).inc())


def record_skill_transition(from_state: object, to_state: object, cause: object) -> None:
    """Count one skill state change ``from_state`` → ``to_state`` with its D-28 cause."""
    labels = _labels("teach_skill_transition", **{"from": (from_state, SkillState)},
                     to=(to_state, SkillState), cause=(cause, SkillTransitionCause))
    if labels is not None:
        _safe("teach_skill_transition", lambda: SKILL_TRANSITION.labels(**labels).inc())


def record_skill_test(result: object) -> None:
    """Count one skill test by its result (``explain_mismatch`` included — R-19)."""
    labels = _labels("teach_skill_test", result=(result, SkillTestResult))
    if labels is not None:
        _safe("teach_skill_test", lambda: SKILL_TEST.labels(**labels).inc())


def observe_skill_corrections(step_kind: object, corrections: int) -> None:
    """Observe how many corrections a skill of ``step_kind`` needed (at lock time)."""
    labels = _labels("teach_skill_corrections", step_kind=(step_kind, SkillKind))
    if labels is not None:
        _safe("teach_skill_corrections",
              lambda: SKILL_CORRECTIONS.labels(**labels).observe(float(corrections)))


def record_wiring_parse(source: object, outcome: object) -> None:
    """Count one wiring parse by producer and outcome."""
    labels = _labels("teach_wiring_parse", source=(source, WiringSource),
                     outcome=(outcome, WiringOutcome))
    if labels is not None:
        _safe("teach_wiring_parse", lambda: WIRING_PARSE.labels(**labels).inc())


def record_exam(result: object) -> None:
    """Count one final exam by verdict."""
    labels = _labels("teach_exam", result=(result, ExamVerdict))
    if labels is not None:
        _safe("teach_exam", lambda: EXAM.labels(**labels).inc())


__all__ = [
    "EXAM",
    "IR_CONSENSUS",
    "IR_DRYRUN",
    "IR_EXTRACT",
    "IR_EXTRACT_SECONDS",
    "IR_PENDING",
    "IR_RULE_COMPILE",
    "SKILL_CORRECTIONS",
    "SKILL_TEST",
    "SKILL_TRANSITION",
    "WIRING_PARSE",
    "observe_extract_seconds",
    "observe_skill_corrections",
    "record_consensus",
    "record_dryrun",
    "record_exam",
    "record_extract",
    "record_pending",
    "record_rule_compile",
    "record_skill_test",
    "record_skill_transition",
    "record_wiring_parse",
]
