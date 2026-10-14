"""Prometheus telemetry for degraded Teams intake source resolution.

The aggregate counter uses the default ``prometheus_client`` registry, shared by
the application's existing ``/metrics`` endpoint.  Labels are deliberately a
closed enum: session, tenant, and filename belong in structured logs rather than
metric labels because they are high-cardinality and may contain sensitive data.
"""
from __future__ import annotations

import logging

from prometheus_client import Counter

logger = logging.getLogger("agentops.api.intake_source_metrics")

UPLOADED_DOCUMENT_UNAVAILABLE = "uploaded_document_unavailable"
FALLBACK_REASONS = (UPLOADED_DOCUMENT_UNAVAILABLE,)

TEAMS_INTAKE_SOURCE_FALLBACK = Counter(
    "teams_intake_source_fallback_total",
    "Teams intake source fallbacks after an uploaded document is unavailable",
    ["reason"],
)


def record_intake_source_fallback(reason: str) -> None:
    """Increment the bounded fallback counter without affecting the intake flow."""
    if reason not in FALLBACK_REASONS:
        logger.warning("teams intake fallback metric rejected unknown reason: %s", reason)
        return
    try:
        TEAMS_INTAKE_SOURCE_FALLBACK.labels(reason=reason).inc()
    except Exception as exc:  # noqa: BLE001 - telemetry must never break intake
        logger.warning("teams intake fallback metric write failed (%s): %s", reason, exc)


__all__ = [
    "FALLBACK_REASONS",
    "TEAMS_INTAKE_SOURCE_FALLBACK",
    "UPLOADED_DOCUMENT_UNAVAILABLE",
    "record_intake_source_fallback",
]
