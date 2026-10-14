"""EU AI Act Post-Market Monitoring System (Article 72).

Subscribes to event_bus; emits OpenTelemetry metrics for per-workflow
performance, complaint, and incident counters.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from services.runtime.events import Event, RunFinished, RunStarted

logger = logging.getLogger(__name__)


@dataclass
class WorkflowMetrics:
    """Per-workflow post-market monitoring counters."""

    workflow_id: str
    runs_total: int = 0
    runs_succeeded: int = 0
    runs_failed: int = 0
    complaints: int = 0
    incidents: int = 0


class PostMarketMonitor:
    """Post-market monitoring system per EU AI Act Article 72.

    Tracks per-workflow performance metrics and exposes them for
    OpenTelemetry collection and Grafana dashboards.
    """

    def __init__(self) -> None:
        self._metrics: dict[str, WorkflowMetrics] = defaultdict(
            lambda: WorkflowMetrics(workflow_id="unknown")
        )
        self._otel_meter: Any = None
        self._setup_otel()

    def _setup_otel(self) -> None:
        """Best-effort OTel meter setup."""
        try:
            from opentelemetry import metrics

            self._otel_meter = metrics.get_meter("eu_ai_act_post_market")
            self._run_counter = self._otel_meter.create_counter(
                "eu_ai_act_post_market_runs_total",
                description="Total workflow runs tracked for post-market monitoring",
            )
            self._failure_counter = self._otel_meter.create_counter(
                "eu_ai_act_post_market_failures_total",
                description="Total workflow failures",
            )
            self._complaint_counter = self._otel_meter.create_counter(
                "eu_ai_act_post_market_complaints_total",
                description="Total complaints received",
            )
            self._incident_counter = self._otel_meter.create_counter(
                "eu_ai_act_post_market_incidents_total",
                description="Total serious incidents reported",
            )
        except ImportError:
            logger.debug("OpenTelemetry not available; metrics will be in-memory only")

    def _ensure_workflow(self, workflow_id: str) -> WorkflowMetrics:
        if workflow_id not in self._metrics:
            self._metrics[workflow_id] = WorkflowMetrics(workflow_id=workflow_id)
        return self._metrics[workflow_id]

    async def handle_run_started(self, event: Event) -> None:
        """Handle RunStarted event."""
        if not isinstance(event, RunStarted):
            return
        m = self._ensure_workflow(event.workflow_id)
        m.runs_total += 1
        if self._otel_meter:
            self._run_counter.add(1, {"workflow_id": event.workflow_id})

    async def handle_run_finished(self, event: Event) -> None:
        """Handle RunFinished event."""
        if not isinstance(event, RunFinished):
            return
        # RunFinished doesn't carry workflow_id directly; use run_id lookup
        # For now, track by run_id prefix convention
        workflow_id = event.run_id.rsplit("-", 1)[0] if "-" in event.run_id else event.run_id
        m = self._ensure_workflow(workflow_id)
        if event.status == "succeeded":
            m.runs_succeeded += 1
        elif event.status == "failed":
            m.runs_failed += 1
            if self._otel_meter:
                self._failure_counter.add(1, {"workflow_id": workflow_id})

    def record_complaint(self, workflow_id: str, details: str = "") -> None:
        """Record a user/deployer complaint for a workflow."""
        m = self._ensure_workflow(workflow_id)
        m.complaints += 1
        if self._otel_meter:
            self._complaint_counter.add(1, {"workflow_id": workflow_id})
        logger.info("Post-market complaint recorded: %s — %s", workflow_id, details)

    def record_incident(self, workflow_id: str, incident_id: str = "") -> None:
        """Record a serious incident for a workflow."""
        m = self._ensure_workflow(workflow_id)
        m.incidents += 1
        if self._otel_meter:
            self._incident_counter.add(1, {"workflow_id": workflow_id})
        logger.warning("Post-market incident recorded: %s — %s", workflow_id, incident_id)

    def get_metrics(self, workflow_id: str) -> WorkflowMetrics:
        """Get current metrics for a workflow."""
        return self._ensure_workflow(workflow_id)

    def get_all_metrics(self) -> dict[str, WorkflowMetrics]:
        """Get all tracked workflow metrics."""
        return dict(self._metrics)

    def register_with_event_bus(self, bus: Any) -> None:
        """Subscribe to event bus for automatic tracking."""
        bus.subscribe("RunStarted", self.handle_run_started)
        bus.subscribe("RunFinished", self.handle_run_finished)


# Module-level singleton
post_market_monitor = PostMarketMonitor()
