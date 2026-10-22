"""Prometheus metrics for the Process-IR compose v2 (spec teach-compose-v2 R-12, D-14).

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
    PendingReason,
    RuleCompileResult,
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


__all__ = [
    "IR_CONSENSUS",
    "IR_DRYRUN",
    "IR_EXTRACT",
    "IR_EXTRACT_SECONDS",
    "IR_PENDING",
    "IR_RULE_COMPILE",
    "observe_extract_seconds",
    "record_consensus",
    "record_dryrun",
    "record_extract",
    "record_pending",
    "record_rule_compile",
]
