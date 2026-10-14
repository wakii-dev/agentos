"""Tests for EU AI Act serious incident reporting."""

import datetime

import pytest

from services.runtime.eu_ai_act.serious_incident import (
    IncidentSeverity,
    SeriousIncident,
    classify_severity,
    generate_incident_report,
    save_incident_report,
)


class TestSeverityClassification:
    """Article 73 severity classification."""

    def test_standard_default(self):
        result = classify_severity()
        assert result == IncidentSeverity.STANDARD

    def test_widespread_infringement(self):
        result = classify_severity(widespread=True)
        assert result == IncidentSeverity.WIDESPREAD_INFRINGEMENT

    def test_widespread_by_affected_count(self):
        result = classify_severity(affected_persons=1500)
        assert result == IncidentSeverity.WIDESPREAD_INFRINGEMENT

    def test_critical_infrastructure(self):
        result = classify_severity(affects_critical_infrastructure=True)
        assert result == IncidentSeverity.CRITICAL_INFRASTRUCTURE

    def test_widespread_takes_priority(self):
        """Widespread is more urgent (2 days) than critical infra (10 days)."""
        result = classify_severity(
            widespread=True, affects_critical_infrastructure=True
        )
        assert result == IncidentSeverity.WIDESPREAD_INFRINGEMENT


class TestDeadlines:
    """Reporting deadline calculations."""

    def test_standard_15_days(self):
        incident = SeriousIncident(
            severity=IncidentSeverity.STANDARD,
            detected_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
        )
        assert incident.deadline == datetime.datetime(2026, 1, 16, tzinfo=datetime.timezone.utc)

    def test_widespread_2_days(self):
        incident = SeriousIncident(
            severity=IncidentSeverity.WIDESPREAD_INFRINGEMENT,
            detected_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
        )
        assert incident.deadline == datetime.datetime(2026, 1, 3, tzinfo=datetime.timezone.utc)

    def test_critical_infra_10_days(self):
        incident = SeriousIncident(
            severity=IncidentSeverity.CRITICAL_INFRASTRUCTURE,
            detected_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
        )
        assert incident.deadline == datetime.datetime(2026, 1, 11, tzinfo=datetime.timezone.utc)

    def test_is_overdue_past_deadline(self):
        incident = SeriousIncident(
            severity=IncidentSeverity.STANDARD,
            detected_at=datetime.datetime(2020, 1, 1, tzinfo=datetime.timezone.utc),
        )
        assert incident.is_overdue is True

    def test_not_overdue_future(self):
        incident = SeriousIncident(
            severity=IncidentSeverity.STANDARD,
            detected_at=datetime.datetime.now(datetime.timezone.utc),
        )
        assert incident.is_overdue is False
        assert incident.days_remaining > 0


class TestReportGeneration:
    """Incident report markdown generation."""

    def test_generates_markdown(self):
        incident = SeriousIncident(
            workflow_id="finance.tax_reconciliation.v2",
            severity=IncidentSeverity.STANDARD,
            description="Test incident",
            impact="No real impact",
        )
        report = generate_incident_report(incident)
        assert "# Serious Incident Report" in report
        assert incident.incident_id in report
        assert "finance.tax_reconciliation.v2" in report
        assert "15" in report  # 15 days deadline

    def test_save_creates_file(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        incident = SeriousIncident(
            workflow_id="test.workflow.v1",
            severity=IncidentSeverity.WIDESPREAD_INFRINGEMENT,
            description="Test",
        )
        path = save_incident_report(incident)
        assert path.exists()
        content = path.read_text()
        assert incident.incident_id in content
