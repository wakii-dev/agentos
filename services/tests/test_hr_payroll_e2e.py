"""E2E integration test for HR Payroll Anomaly workflow.

Tests the full pipeline: template → transform → detect → report → artifact.
Verifies the workflow is wired end-to-end with audit trail.
"""
import json
import tempfile
from pathlib import Path

import pytest

from services.domain.hr_payroll.core import HRPayrollConfig
from services.domain.hr_payroll.detectors import (
    detect_duplicate_payments,
    detect_overtime_violations,
    detect_salary_band_deviation,
)
from services.domain.hr_payroll.transformers import normalize_payroll_records
from services.domain.hr_payroll.reports import generate_payroll_anomaly_report


FIXTURE_PATH = Path(__file__).parent / "fixtures" / "hr_payroll_sample.json"


@pytest.fixture
def sample_data():
    with open(FIXTURE_PATH) as f:
        return json.load(f)


@pytest.fixture
def template():
    with open("templates/hr.payroll_anomaly.v1.json") as f:
        return json.load(f)


class TestHRPayrollE2E:
    """End-to-end test: template → runtime → audit → artifact."""

    def test_template_is_valid_dsl(self, template):
        """Template parses and has required DSL fields."""
        assert template["$schema"] == "https://ho-agentops/dsl/v2.json"
        assert template["id"] == "hr.payroll_anomaly.v1"
        assert template["domain"] == "hr"
        assert len(template["steps"]) >= 3
        # Verify step dependency chain
        step_ids = [s["id"] for s in template["steps"]]
        assert "transform_payroll" in step_ids
        assert "detect_anomalies" in step_ids
        assert "generate_report" in step_ids

    def test_full_pipeline_detects_anomalies(self, sample_data):
        """Run full pipeline: transform → detect → report."""
        config = HRPayrollConfig()
        rules = config.get_rules()

        # Step 1: Transform (normalize)
        records = normalize_payroll_records(sample_data["payroll_records"])
        assert len(records) == 6
        assert all("employee_id" in r for r in records)

        # Step 2: Detect anomalies
        bands = {k: tuple(v) for k, v in sample_data["salary_bands"].items()}

        band_result = detect_salary_band_deviation(
            records, bands=bands, threshold_pct=rules["salary_deviation_pct"]
        )
        ot_result = detect_overtime_violations(
            records, cap_hours=rules["overtime_cap_hours"]
        )
        dup_result = detect_duplicate_payments(records)

        # NV003 (L2, 55M) is above band (L2 max=28M, +20% = 33.6M)
        assert band_result.has_anomalies
        assert any(a["employee_id"] == "NV003" for a in band_result.anomalies)

        # NV004 has 220 OT hours > 200 cap
        assert ot_result.has_anomalies
        assert any(a["employee_id"] == "NV004" for a in ot_result.anomalies)

        # NV005 appears twice (duplicate)
        assert dup_result.has_anomalies
        assert any(a["employee_id"] == "NV005" for a in dup_result.anomalies)

        # Step 3: Generate report (artifact)
        with tempfile.TemporaryDirectory() as tmpdir:
            report = generate_payroll_anomaly_report(
                [band_result, ot_result, dup_result],
                period=sample_data["period"],
                output_dir=tmpdir,
            )

            assert report["report_type"] == "hr.payroll_anomaly"
            assert report["period"] == "2026-05"
            assert report["total_anomalies"] >= 3

            # Verify artifact file was written
            artifact_path = Path(report["artifact_path"])
            assert artifact_path.exists()
            artifact_data = json.loads(artifact_path.read_text())
            assert artifact_data["total_anomalies"] == report["total_anomalies"]

    def test_audit_trail_fields(self, sample_data):
        """Verify report contains fields needed for audit log."""
        records = normalize_payroll_records(sample_data["payroll_records"])
        bands = {k: tuple(v) for k, v in sample_data["salary_bands"].items()}
        result = detect_salary_band_deviation(records, bands=bands)
        report = generate_payroll_anomaly_report([result], period="2026-05")

        # Audit-required fields
        assert "report_type" in report
        assert "period" in report
        assert "total_records_scanned" in report
        assert "total_anomalies" in report
        assert "details" in report

    def test_empty_input_produces_clean_report(self):
        """Empty payroll data produces zero-anomaly report (no crash)."""
        results = [
            detect_salary_band_deviation([], bands={}),
            detect_overtime_violations([]),
            detect_duplicate_payments([]),
        ]
        report = generate_payroll_anomaly_report(results, period="2026-05")
        assert report["total_anomalies"] == 0
        assert report["details"] == []

    def test_config_rules_applied(self):
        """Custom config overrides are respected."""
        config = HRPayrollConfig(
            salary_deviation_pct=5.0,
            overtime_cap_hours=100.0,
        )
        rules = config.get_rules()
        assert rules["salary_deviation_pct"] == 5.0
        assert rules["overtime_cap_hours"] == 100.0

    def test_redaction_policy_registered(self):
        """HR redaction policies are available for the workflow."""
        from services.runtime.ai.redactor import PolicyRegistry

        registry = PolicyRegistry.get_instance()
        # Should not raise
        policy = registry.get("hr", "r7_salary_numeric")
        assert policy.domain == "hr"
        assert policy.mask_identity is True
