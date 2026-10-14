"""Tests for EU AI Act post-market monitoring system."""

import pytest

from services.runtime.eu_ai_act.post_market_monitoring import (
    PostMarketMonitor,
    WorkflowMetrics,
    post_market_monitor,
)
from services.runtime.events import RunFinished, RunStarted

import datetime


@pytest.fixture
def monitor():
    return PostMarketMonitor()


class TestPostMarketMonitor:
    """Post-market monitoring per Article 72."""

    @pytest.mark.asyncio
    async def test_handle_run_started(self, monitor):
        event = RunStarted(
            run_id="run-001",
            workflow_id="finance.tax_reconciliation.v2",
            domain="finance",
            initiator="user@frt.vn",
            started_at=datetime.datetime.now(datetime.timezone.utc),
        )
        await monitor.handle_run_started(event)
        m = monitor.get_metrics("finance.tax_reconciliation.v2")
        assert m.runs_total == 1

    @pytest.mark.asyncio
    async def test_handle_run_finished_success(self, monitor):
        event = RunFinished(
            run_id="finance.tax_reconciliation.v2-001",
            status="succeeded",
            finished_at=datetime.datetime.now(datetime.timezone.utc),
        )
        await monitor.handle_run_finished(event)
        m = monitor.get_metrics("finance.tax_reconciliation.v2")
        assert m.runs_succeeded == 1

    @pytest.mark.asyncio
    async def test_handle_run_finished_failure(self, monitor):
        event = RunFinished(
            run_id="finance.tax_reconciliation.v2-002",
            status="failed",
            finished_at=datetime.datetime.now(datetime.timezone.utc),
            error="timeout",
        )
        await monitor.handle_run_finished(event)
        m = monitor.get_metrics("finance.tax_reconciliation.v2")
        assert m.runs_failed == 1

    def test_record_complaint(self, monitor):
        monitor.record_complaint("finance.tax_reconciliation.v2", "Incorrect output")
        m = monitor.get_metrics("finance.tax_reconciliation.v2")
        assert m.complaints == 1

    def test_record_incident(self, monitor):
        monitor.record_incident("finance.tax_reconciliation.v2", "SI-001")
        m = monitor.get_metrics("finance.tax_reconciliation.v2")
        assert m.incidents == 1

    def test_get_all_metrics(self, monitor):
        monitor.record_complaint("wf1", "test")
        monitor.record_complaint("wf2", "test")
        all_m = monitor.get_all_metrics()
        assert len(all_m) == 2

    def test_register_with_event_bus(self, monitor):
        """Verify registration doesn't raise."""
        from services.runtime.event_bus import InProcessEventBus

        bus = InProcessEventBus()
        monitor.register_with_event_bus(bus)
        assert "RunStarted" in bus._subscribers
        assert "RunFinished" in bus._subscribers

    def test_singleton_exists(self):
        assert post_market_monitor is not None
