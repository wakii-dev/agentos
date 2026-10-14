"""Prometheus metrics for the session liveness probe.

Harness component: **AgentOps** (observability). The probe drives an EXTERNAL call
(pool acquisition + a real browser navigation against a third-party portal), so per
steering it must expose a latency histogram and an error counter; the outcome counter
additionally makes the alive/dead/unknown mix visible, which is what tells operators
whether the harness is verifying sessions or merely failing to.

Mirrors the shape of ``services/runtime/memory/metrics.py`` (module-level singletons,
scraped by the existing ``/metrics`` endpoint). Recording helpers never raise: a metrics
backend problem must not change a liveness verdict.
"""
from __future__ import annotations

import logging

from prometheus_client import Counter, Histogram

logger = logging.getLogger("agentops.runtime.session_probe")

# Phases: "acquire" (pool), "navigate" (goto), "settle" (sample loop), "probe" (total).
SESSION_PROBE_LATENCY = Histogram(
    "agentops_session_probe_latency_seconds",
    "Session liveness probe latency by phase",
    ["phase"],
    buckets=(0.1, 0.25, 0.5, 1, 2, 3, 5, 10, 15, 25, 40),
)

SESSION_PROBE_OUTCOMES = Counter(
    "agentops_session_probe_outcomes_total",
    "Session liveness probe outcomes by status and reason",
    ["status", "reason"],
)

SESSION_PROBE_ERRORS = Counter(
    "agentops_session_probe_errors_total",
    "Session liveness probe failures by phase and error kind",
    ["phase", "kind"],
)

# One sample per session-gate evaluation (``session_run_gate``): which dispatch lane
# asked and whether it passed or was refused, so a lane that starts silently blocking
# every run (or one that stops gating at all) is visible without reading logs.
SESSION_GATE_DECISIONS = Counter(
    "agentops_session_gate_decisions_total",
    "Session run-gate decisions by dispatch lane and refusal code ('pass' when allowed)",
    ["lane", "code"],
)


# TD-0131: a refusal caused by INFRASTRUCTURE is a different operational event from a
# refusal caused by a session the owner must fix, and only the owner-actionable kind raises
# an owner alert (alerting on pool outages would be a storm the owner cannot act on). This
# counter is the operator's side of that split: it counts refusals whose recommended action
# is ``retry`` — pool acquisition failed, navigation failed, the settle cap was exhausted, a
# probe was unavailable. A non-zero rate means the platform, not the user, is broken.
SESSION_GATE_INFRA_REFUSALS = Counter(
    "agentops_session_gate_infra_refusals_total",
    "Session gate refusals caused by harness/infrastructure failure, by lane and reason",
    ["lane", "reason"],
)


def record_infra_refusal(lane: str, reason: str) -> None:
    """Count an infrastructure-caused refusal. Never raises — observability only."""
    try:
        SESSION_GATE_INFRA_REFUSALS.labels(lane=str(lane), reason=str(reason)).inc()
    except (ValueError, KeyError):  # pragma: no cover - label/registry misuse only
        logger.debug("infra refusal metric rejected for lane=%s", lane, exc_info=True)


def observe_latency(phase: str, seconds: float) -> None:
    try:
        SESSION_PROBE_LATENCY.labels(phase=phase).observe(max(0.0, seconds))
    except (ValueError, KeyError):  # pragma: no cover - label/registry misuse only
        logger.debug("probe latency metric rejected for phase=%s", phase, exc_info=True)


def record_outcome(status: str, reason: str) -> None:
    try:
        SESSION_PROBE_OUTCOMES.labels(status=str(status), reason=str(reason)).inc()
    except (ValueError, KeyError):  # pragma: no cover
        logger.debug("probe outcome metric rejected", exc_info=True)


def record_error(phase: str, kind: str) -> None:
    try:
        SESSION_PROBE_ERRORS.labels(phase=phase, kind=kind).inc()
    except (ValueError, KeyError):  # pragma: no cover
        logger.debug("probe error metric rejected for phase=%s", phase, exc_info=True)


def record_gate(lane: str, code: str) -> None:
    try:
        SESSION_GATE_DECISIONS.labels(lane=str(lane), code=str(code)).inc()
    except (ValueError, KeyError):  # pragma: no cover
        logger.debug("session gate metric rejected for lane=%s", lane, exc_info=True)


__all__ = [
    "SESSION_GATE_DECISIONS",
    "SESSION_GATE_INFRA_REFUSALS",
    "record_infra_refusal",
    "SESSION_PROBE_ERRORS",
    "SESSION_PROBE_LATENCY",
    "SESSION_PROBE_OUTCOMES",
    "observe_latency",
    "record_error",
    "record_gate",
    "record_outcome",
]
