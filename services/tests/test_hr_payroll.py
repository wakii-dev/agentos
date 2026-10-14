"""Tests for HR Payroll domain pack."""
import pytest

from services.domain.hr_payroll.core import HRPayrollConfig
from services.domain.hr_payroll.detectors import (
    detect_duplicate_payments,
    detect_overtime_violations,
    detect_salary_band_deviation,
)
from services.domain.hr_payroll.transformers import compute_pit, normalize_payroll_records
from services.domain.hr_payroll.reports import generate_payroll_anomaly_report


class TestHRPayrollConfig:
    def test_default_config(self):
        cfg = HRPayrollConfig()
        assert cfg.chain_id == "hr_payroll"
        assert cfg.domain == "hr"
        rules = cfg.get_rules()
        assert rules["salary_deviation_pct"] == 20.0
        assert rules["overtime_cap_hours"] == 200.0

    def test_custom_config(self):
        cfg = HRPayrollConfig(config={"custom_key": "value"})
        rules = cfg.get_rules()
        assert rules["custom_key"] == "value"


class TestSalaryBandDetector:
    def test_no_anomalies(self):
        records = [
            {"employee_id": "E001", "grade": "L3", "gross_salary": 25_000_000},
            {"employee_id": "E002", "grade": "L3", "gross_salary": 28_000_000},
        ]
        bands = {"L3": (20_000_000, 30_000_000)}
        result = detect_salary_band_deviation(records, bands=bands)
        assert not result.has_anomalies
        assert result.total_records == 2

    def test_above_band(self):
        records = [
            {"employee_id": "E001", "grade": "L3", "gross_salary": 50_000_000},
        ]
        bands = {"L3": (20_000_000, 30_000_000)}
        result = detect_salary_band_deviation(records, bands=bands)
        assert result.has_anomalies
        assert result.anomalies[0]["anomaly_type"] == "above_band"

    def test_below_band(self):
        records = [
            {"employee_id": "E001", "grade": "L3", "gross_salary": 10_000_000},
        ]
        bands = {"L3": (20_000_000, 30_000_000)}
        result = detect_salary_band_deviation(records, bands=bands)
        assert result.has_anomalies
        assert result.anomalies[0]["anomaly_type"] == "below_band"


class TestOvertimeDetector:
    def test_no_violations(self):
        records = [
            {"employee_id": "E001", "overtime_hours": 50, "period": "2026-05"},
        ]
        result = detect_overtime_violations(records)
        assert not result.has_anomalies

    def test_overtime_exceeded(self):
        records = [
            {"employee_id": "E001", "overtime_hours": 250, "period": "2026-05"},
            {"employee_id": "E002", "overtime_hours": 100, "period": "2026-05"},
        ]
        result = detect_overtime_violations(records)
        assert result.flagged_count == 1
        assert result.anomalies[0]["employee_id"] == "E001"


class TestDuplicatePayments:
    def test_no_duplicates(self):
        records = [
            {"employee_id": "E001", "period": "2026-05", "net_amount": 20_000_000},
            {"employee_id": "E002", "period": "2026-05", "net_amount": 25_000_000},
        ]
        result = detect_duplicate_payments(records)
        assert not result.has_anomalies

    def test_duplicate_detected(self):
        records = [
            {"employee_id": "E001", "period": "2026-05", "net_amount": 20_000_000},
            {"employee_id": "E001", "period": "2026-05", "net_amount": 20_000_000},
        ]
        result = detect_duplicate_payments(records)
        assert result.flagged_count == 2
        assert result.anomalies[0]["anomaly_type"] == "duplicate_payment"


class TestTransformers:
    def test_normalize_payroll(self):
        raw = [{"ma_nv": "E001", "ho_ten": "Nguyễn Văn Mẫu", "luong_gross": 30_000_000}]
        cmap = {"employee_id": "ma_nv", "employee_name": "ho_ten", "gross_salary": "luong_gross"}
        result = normalize_payroll_records(raw, column_map=cmap)
        assert result[0]["employee_id"] == "E001"
        assert result[0]["gross_salary"] == 30_000_000

    def test_compute_pit_no_dependents(self):
        # 30M gross, no dependents: taxable = 30M - 11M = 19M
        # 5M*5% + 5M*10% + 8M*15% + 1M*20% = 250k + 500k + 1.2M + 200k = 2.15M
        tax = compute_pit(30_000_000)
        assert abs(tax - 2_150_000) < 1

    def test_compute_pit_with_dependents(self):
        # 30M gross, 1 dependent: taxable = 30M - 11M - 4.4M = 14.6M
        # 5M*5% + 5M*10% + 4.6M*15% = 250k + 500k + 690k = 1.44M
        tax = compute_pit(30_000_000, dependents=1)
        assert abs(tax - 1_440_000) < 1


class TestReports:
    def test_generate_report(self):
        from services.domain.hr_payroll.detectors import PayrollAnomalyResult

        results = [
            PayrollAnomalyResult(
                anomalies=[{"employee_id": "E001", "anomaly_type": "above_band"}],
                total_records=10,
                flagged_count=1,
            )
        ]
        report = generate_payroll_anomaly_report(results, period="2026-05")
        assert report["report_type"] == "hr.payroll_anomaly"
        assert report["total_anomalies"] == 1
        assert report["anomalies_by_type"]["above_band"] == 1
