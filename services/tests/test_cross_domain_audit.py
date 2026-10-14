"""Tests for cross-domain audit trail aggregation."""
from __future__ import annotations

from services.runtime.cross_domain.audit_aggregator import AuditAggregator


class TestAuditAggregator:
    def test_start_trail(self) -> None:
        agg = AuditAggregator()
        trail = agg.start_trail("run-1", workflow_name="test", tenant_id="t1")
        assert trail.workflow_run_id == "run-1"
        assert trail.status == "running"
        assert trail.tenant_id == "t1"
        assert trail.started_at is not None

    def test_record_entry(self) -> None:
        agg = AuditAggregator()
        agg.start_trail("run-1", tenant_id="t1")
        entry = agg.record(
            "run-1",
            step_id="step-1",
            domain="tax_reconciliation",
            action="reconcile",
            actor="system",
            details={"records": 100},
        )
        assert entry.step_id == "step-1"
        assert entry.domain == "tax_reconciliation"
        assert entry.tenant_id == "t1"

    def test_trail_tracks_domains(self) -> None:
        agg = AuditAggregator()
        agg.start_trail("run-1")
        agg.record("run-1", step_id="s1", domain="tax", action="run")
        agg.record("run-1", step_id="s2", domain="bank", action="run")
        agg.record("run-1", step_id="s3", domain="tax", action="run")
        trail = agg.get_trail("run-1")
        assert trail is not None
        assert trail.domains_involved == ["tax", "bank"]

    def test_trail_counts_steps(self) -> None:
        agg = AuditAggregator()
        agg.start_trail("run-1")
        agg.record("run-1", step_id="s1", domain="d1", action="a", status="completed")
        agg.record("run-1", step_id="s2", domain="d2", action="a", status="failed")
        trail = agg.get_trail("run-1")
        assert trail is not None
        assert trail.total_steps == 2
        assert trail.completed_steps == 1
        assert trail.failed_steps == 1

    def test_finish_trail(self) -> None:
        agg = AuditAggregator()
        agg.start_trail("run-1")
        agg.record("run-1", step_id="s1", domain="d1", action="a")
        trail = agg.finish_trail("run-1", status="completed")
        assert trail is not None
        assert trail.status == "completed"
        assert trail.finished_at is not None

    def test_get_trails_for_tenant(self) -> None:
        agg = AuditAggregator()
        agg.start_trail("run-1", tenant_id="t1")
        agg.start_trail("run-2", tenant_id="t2")
        agg.start_trail("run-3", tenant_id="t1")
        trails = agg.get_trails_for_tenant("t1")
        assert len(trails) == 2
        assert all(t.tenant_id == "t1" for t in trails)

    def test_auto_creates_trail_on_record(self) -> None:
        agg = AuditAggregator()
        agg.record("new-run", step_id="s1", domain="d1", action="a")
        trail = agg.get_trail("new-run")
        assert trail is not None
        assert trail.total_steps == 1

    def test_nonexistent_trail_returns_none(self) -> None:
        agg = AuditAggregator()
        assert agg.get_trail("nonexistent") is None
