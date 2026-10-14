"""Prometheus telemetry for the teams/new entry funnel.

Spec: docs/specs/teams-unified-flow.html — R-13 (per-phase telemetry on the ONE
unified start surface so we can analyse time-to-value + drop-off by the kind of
input the user seeded step 1 with: a typed description, an uploaded source, or
both). This SUPERSEDES the old conversational-vs-wizard ``entry_mode`` dimension
(teams-new-ai-native-redesign T-2.5.2) — the binary entry-mode fork is gone.

Metrics live on the DEFAULT prometheus_client registry (same convention as
``authz_metrics`` / ``runtime.ai.metrics``) so they ride the existing ``/metrics``
endpoint exposed in ``app.py`` (Instrumentator().expose) — NO second registry.

Label cardinality is deliberately bounded: ``input_type`` (3) × ``phase`` (5) ×
``event`` (3). Usernames / session ids NEVER appear in labels (PII + cardinality)
— the per-phase audit row carries the actor for triage.
"""
from __future__ import annotations

import logging
from typing import Any

from prometheus_client import Counter, Histogram

logger = logging.getLogger("agentops.api.teams_telemetry")

# teams-unified-flow (R-13): the step-1 input type that seeded a session — a typed
# NL description, an uploaded source (BRD/sample/API), or both. Bounded enum so a
# stray client value can never explode metric cardinality.
INPUT_TYPES = ("text", "upload", "both")
DEFAULT_INPUT_TYPE = "text"

# Wizard phases (mirror routes_teams._ALLOWED_PHASES — not imported to keep this
# module free of the heavy routes import) — the canvas progress steps.
PHASES = ("recruit", "propose", "orchestrate", "trial", "activate")
# Funnel transition kinds: entered a phase, completed it, or dropped (abandoned).
EVENTS = ("enter", "complete", "drop")


def normalize_input_type(value: Any) -> str:
    """Clamp an arbitrary client value to the allowed input-type enum, defaulting
    to ``text`` — a stray/unknown value never lands in a metric label (same
    fail-safe pattern as the form_draft scheduleMode clamp)."""
    return value if value in INPUT_TYPES else DEFAULT_INPUT_TYPE


TEAMS_PHASE_TRANSITIONS = Counter(
    "teams_phase_transitions_total",
    "teams/new funnel phase transitions, tagged by the step-1 input type",
    ["input_type", "phase", "event"],
)

# Time-to-value: seconds from session start to a phase transition. Bucketed for a
# coarse funnel histogram (sub-minute → ~half-hour) so we can compare how fast each
# step-1 input type reaches propose/activate without storing per-user timings.
TEAMS_TIME_TO_VALUE = Histogram(
    "teams_time_to_value_seconds",
    "Seconds from team-session start to a funnel phase transition",
    ["input_type", "phase", "event"],
    buckets=[5, 15, 30, 60, 120, 300, 600, 1200, 1800],
)


def record_phase_transition(
    input_type: str, phase: str, event: str,
    *, elapsed_seconds: float | None = None,
) -> None:
    """Increment the funnel counter (+ observe time-to-value when provided).

    Inputs are pre-validated by the route; this is the single metric-write door so
    the labels stay consistent. Metric writes never raise on valid labels, but we
    guard defensively — telemetry must never fail the request that emitted it."""
    it = normalize_input_type(input_type)
    try:
        TEAMS_PHASE_TRANSITIONS.labels(input_type=it, phase=phase, event=event).inc()
        if elapsed_seconds is not None and elapsed_seconds >= 0:
            TEAMS_TIME_TO_VALUE.labels(
                input_type=it, phase=phase, event=event,
            ).observe(float(elapsed_seconds))
    except (ValueError, KeyError) as exc:  # malformed label — log, don't crash
        logger.warning("teams telemetry metric write failed (%s/%s/%s): %s",
                       it, phase, event, exc)


__all__ = [
    "EVENTS",
    "INPUT_TYPES",
    "PHASES",
    "TEAMS_PHASE_TRANSITIONS",
    "TEAMS_TIME_TO_VALUE",
    "normalize_input_type",
    "record_phase_transition",
]
