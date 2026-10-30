"""Persist WHY a KB question was not answered — ``kb_unanswered.diagnosis`` (R-1/R-2).

Harness component 6 (Observability). ``kb_answer_frames.refuse`` is the one door that
writes a backlog row; right after :func:`kb_answer_store.log_unanswered` returns the
row id it calls :func:`record`, which:

1. :func:`build` — the turn's :class:`~services.runtime.ai.kb_turn_trace.TurnTrace`
   (``to_dict()``) plus what only the door knows: the row's ``reason`` /
   ``stopped_at_tier`` / ``verdict`` (the trace's ``stop.tier``/``verdict`` are still
   ``null`` then — the ``done`` frame comes after the row) and the per-turn rerank
   status, which separates ``off`` (tier disabled) from ``degraded`` /
   ``misconfigured`` (:func:`rerank_status`, read from ``knowledge.component_health``);
2. :func:`kb_unanswered_groups.classify` — the deterministic cause group (rules =
   versioned data);
3. one ``UPDATE`` of the row's ``diagnosis`` / ``diagnosis_group`` /
   ``diagnosis_version`` and ``agentos_kb_unanswered_total{group}``.

**Redaction-safe.** Everything that goes into the column passes
``kb_turn_trace.redaction_safe`` (identifiers, numbers, booleans; prose becomes
``"<dropped>"``): the question exists in it only as length / word count / sha12.

**Best-effort, never retracting the refusal.** Same posture as ``log_unanswered``: a
failure is logged at ERROR (a lost improvement signal, not a user-visible fault), the
row keeps NULL diagnosis columns, and the counter still ticks (``undiagnosed`` when
the diagnosis could not even be built).
"""
from __future__ import annotations

import logging
import pathlib
from typing import Any

from . import kb_turn_trace as trace_mod
from . import kb_unanswered_groups as groups_mod

logger = logging.getLogger(__name__)

#: JSON Schema of :func:`build` output (the column's contract; tests validate every
#: written row against it — its ``safe`` definition IS the redaction rule).
SCHEMA_PATH = pathlib.Path(__file__).with_name("kb_unanswered_diagnosis.schema.json")

#: Counter label when the diagnosis itself could not be built.
UNDIAGNOSED = "undiagnosed"


def rerank_status(trace_label: str | None) -> str:
    """Per-turn rerank status: ``applied`` · ``skipped`` (< 2 hits) · ``off`` ·
    ``degraded`` · ``misconfigured`` · ``not_applied`` (configured and healthy, but
    this turn's call did not happen — empty passages / a redaction fault).

    The trace alone says ``not_applied`` for off AND broken; the component state
    (latest observation in this process — the turn's own call, which ran a moment
    ago, or a probe) tells them apart. Never raises."""
    if trace_label != "not_applied":
        return str(trace_label or "skipped")
    try:
        from ..knowledge.rerank import get_rerank_provider

        provider = get_rerank_provider()
    except Exception:  # noqa: BLE001 - resolution failing IS the misconfiguration
        return "misconfigured"
    if provider is None:
        return "off"
    try:
        from ..knowledge import component_health

        status = component_health.state("rerank").status
    except Exception:  # noqa: BLE001 - observability must never cost a turn
        logger.debug("rerank component state unreadable", exc_info=True)
        return "not_applied"
    return status if status in ("degraded", "misconfigured") else "not_applied"


def build(turn: Any, *, reason: str, tier: str, verdict: str) -> dict[str, Any]:
    """The diagnosis JSON of one refused turn (redaction-safe; see module docstring)."""
    trace = trace_mod.trace_of(turn)
    if trace.redaction is None:  # a door that did not note it: the row's own question
        trace.note_redaction(getattr(turn, "redacted_question", "") or "")
    diagnosis = trace.to_dict()
    backends = dict(diagnosis.get("backends") or {})
    backends["rerank_status"] = rerank_status(backends.get("rerank"))
    diagnosis["backends"] = backends
    diagnosis["row"] = {"reason": reason, "stopped_at_tier": tier, "verdict": verdict}
    return trace_mod.redaction_safe(diagnosis)


def diagnosis_version() -> str:
    """``<trace version>/<rules version>`` — stored on every row."""
    return f"{trace_mod.TRACE_VERSION}/{groups_mod.version()}"


def record(turn: Any, row_id: int | None, *, reason: str, tier: str,
           verdict: str) -> str | None:
    """Diagnose + classify + persist onto backlog row ``row_id``. Returns the group
    (``None`` when no row was written). Never raises."""
    if row_id is None:
        return None
    from .metrics import KB_UNANSWERED

    try:
        diagnosis = build(turn, reason=reason, tier=tier, verdict=verdict)
        group = groups_mod.classify(diagnosis)
        version = diagnosis_version()
    except Exception as exc:  # noqa: BLE001 - see module docstring
        logger.error("kb_unanswered %s: diagnosis build failed: %s", row_id, exc)
        KB_UNANSWERED.labels(group=UNDIAGNOSED).inc()
        return None
    KB_UNANSWERED.labels(group=group).inc()
    conn = getattr(turn, "conn", None)
    try:
        from psycopg.types.json import Json

        with conn.cursor() as cur:
            cur.execute(
                "UPDATE kb_unanswered SET diagnosis = %s, diagnosis_group = %s, "
                "diagnosis_version = %s WHERE id = %s AND tenant_id = %s",
                (Json(diagnosis), group, version, int(row_id), turn.tenant_id))
        conn.commit()
    except Exception as exc:  # noqa: BLE001 - never retract the refusal
        logger.error("kb_unanswered %s: diagnosis write failed: %s", row_id, exc)
        try:
            if conn is not None:
                conn.rollback()
        except Exception:  # noqa: BLE001 - cleanup only
            logger.debug("kb_unanswered diagnosis rollback failed", exc_info=True)
    return group


__all__ = ["SCHEMA_PATH", "UNDIAGNOSED", "build", "diagnosis_version", "record", "rerank_status"]
