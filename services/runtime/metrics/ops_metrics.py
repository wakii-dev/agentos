"""Operational Prometheus metrics for the value-metrics pipeline (R-10, R-14).

Module-level metric instances (idiomatic prometheus-client) plus a ``measure``
context manager that records compute latency + an error counter around each
pipeline step.

Label cardinality is bounded ON PURPOSE: we only ever label by ``tenant`` and
``workflow`` (both low-cardinality enterprise dimensions) and by the pipeline
``stage`` — NEVER by ``run_id`` or any per-request identifier (that would blow up
the time-series count). Callers that don't have a bounded value pass nothing.
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator

from prometheus_client import Counter, Histogram

# ── Pipeline compute observability (R-14) ────────────────────────────────────
# One histogram + one error counter, labelled only by the pipeline stage name
# (a fixed, small set: automation_rate, escalation_rate, cycle_time, …).
VALUE_COMPUTE_LATENCY = Histogram(
    "agentos_value_compute_seconds",
    "Latency of a value-metrics compute stage",
    ["stage"],
    buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5],
)
VALUE_COMPUTE_ERRORS = Counter(
    "agentos_value_compute_errors_total",
    "Errors raised while computing a value-metrics stage",
    ["stage"],
)

# ── Operational run/step/approval counters (R-10) ────────────────────────────
# Labelled by bounded enterprise dimensions only (status/decision + tenant +
# workflow). These are incremented by the runtime as runs/steps/approvals reach
# terminal states; the value pipeline reads aggregates from the DB, so these are
# the *live* operational signal complementing the durable snapshots.
RUNS_TOTAL = Counter(
    "agentos_runs_total",
    "Runs reaching a terminal state",
    ["status", "tenant", "workflow"],
)
RUN_DURATION = Histogram(
    "agentos_run_duration_seconds",
    "Completed-run wall-clock duration",
    ["tenant", "workflow"],
    buckets=[1, 5, 15, 30, 60, 120, 300, 600, 1800, 3600],
)
APPROVALS_TOTAL = Counter(
    "agentos_approvals_total",
    "Approval decisions recorded",
    ["decision", "tenant", "workflow"],
)
#: approval-policy-admin R-13: one per run-time reading of an approval-step policy —
#: ``mode`` = ``auto`` | ``inherit_parent``; ``outcome`` = ``auto_approved`` | ``inherited``
#: | ``fallback_require`` | ``needs_review`` | ``needs_attention`` | ``item_actor_wait`` |
#: ``parent_refused`` (``approval_step_policy.rule_for_run``).
APPROVAL_STEP_POLICY_TOTAL = Counter(
    "agentos_approval_step_policy_total",
    "Approval-step policy decisions at run time, by mode and outcome",
    ["mode", "outcome"],
)
#: ams-w1 R-9: ``approver_from`` resolution — ``assigned`` | ``approver_missing``.
APPROVAL_ASSIGNEE_TOTAL = Counter(
    "agentos_approval_assignee_total",
    "Per-ticket approver (approver_from) resolutions at approval creation",
    ["outcome"],
)
#: ams-approval-card-ticket-info R-8 / AD-18: where a new AMS approval's ``ticket_view`` came
#: from — ``source`` = ``declared`` | ``step_output`` | ``run_card`` | ``jira_read`` |
#: ``key_only``; ``workflow`` = the run's workflow_id (domain-gated, missing ⇒ ``unknown``).
APPROVAL_TICKET_VIEW_TOTAL = Counter(
    "agentos_approval_ticket_view_total",
    "Source of the ticket_view put on a new approval card, by workflow",
    ["source", "workflow"],
)
#: Why the fresh Jira read (source 4) gave nothing — ``reason`` = ``no_server`` |
#: ``not_owner_server`` | ``no_usage`` | ``auth`` | ``timeout`` | ``error``.
APPROVAL_TICKET_READ_FAILED_TOTAL = Counter(
    "agentos_approval_ticket_read_failed_total",
    "Fresh Jira reads for an approval card that did not return the ticket, by reason",
    ["reason", "workflow"],
)
#: cross-tenant-staff R-8: a person's call in another tenant through a lead grant —
#: ``kind`` = ``pat`` | ``session``; ``outcome`` = ``used`` | ``refused`` | ``revoked``.
CROSS_TENANT_STAFF_USE_TOTAL = Counter(
    "agentos_cross_tenant_staff_use_total",
    "Calls made in another tenant under a cross-tenant staff grant (or refused for lack of one)",
    ["kind", "outcome"],
)
STEP_AUTO_TOTAL = Counter(
    "agentos_step_auto_total",
    "Decision steps that auto-completed (no human gate)",
    ["tenant", "workflow"],
)
STEP_GATED_TOTAL = Counter(
    "agentos_step_gated_total",
    "Decision steps that were human-gated (approval or escalate/deny)",
    ["tenant", "workflow"],
)


@contextmanager
def measure(stage: str) -> Iterator[None]:
    """Time a pipeline ``stage`` and count any exception it raises.

    Usage::

        with ops_metrics.measure("automation_rate"):
            ...  # compute

    The latency observation is always recorded (success or failure); on an
    exception we also bump the error counter and re-raise (never swallow).
    """
    start = time.perf_counter()
    try:
        yield
    except Exception:
        VALUE_COMPUTE_ERRORS.labels(stage=stage).inc()
        raise
    finally:
        VALUE_COMPUTE_LATENCY.labels(stage=stage).observe(time.perf_counter() - start)
