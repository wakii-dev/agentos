"""Tests for onboarding data analyzer."""
import pytest

from services.runtime.onboarding.data_analyzer import (
    analyze_csv, analyze_json, _infer_dtype, _detect_pii, ColumnProfile, DataProfile,
)


class TestInferDtype:
    def test_integer(self):
        assert _infer_dtype(["1", "2", "3", "100"]) == "integer"

    def test_float(self):
        assert _infer_dtype(["1.5", "2.3", "3.14"]) == "float"

    def test_date(self):
        assert _infer_dtype(["2024-01-01", "2024-02-15", "2024-03-20"]) == "date"

    def test_string(self):
        assert _infer_dtype(["hello", "world", "foo"]) == "string"

    def test_boolean(self):
        assert _infer_dtype(["true", "false", "true", "false"]) == "boolean"

    def test_empty(self):
        assert _infer_dtype([]) == "unknown"


class TestDetectPii:
    def test_email_by_name(self):
        assert _detect_pii("email_address", []) == "email"

    def test_phone_by_name(self):
        assert _detect_pii("phone_number", []) == "phone"

    def test_cccd_by_name(self):
        assert _detect_pii("cccd", []) == "national_id"

    def test_tax_by_name(self):
        assert _detect_pii("mst", []) == "tax_id"

    def test_name_by_column(self):
        assert _detect_pii("ho_ten", []) == "name"

    def test_email_by_value(self):
        values = ["user@example.com", "test@example.org", "a@example.org"]
        assert _detect_pii("contact", values) == "email"

    def test_no_pii(self):
        assert _detect_pii("amount", ["100", "200"]) is None


class TestAnalyzeCsv:
    def test_basic_csv(self):
        csv_content = "name,email,age\nAlice,alice@test.com,30\nBob,bob@test.com,25"
        profile = analyze_csv(csv_content)
        assert profile.row_count == 2
        assert len(profile.columns) == 3
        assert profile.columns[1].pii_type == "email"

    def test_empty_csv(self):
        profile = analyze_csv("")
        assert profile.row_count == 0

    def test_csv_with_pii(self):
        csv_content = "ho_ten,cccd,phone\nNguyen Van A,012345678901,0912345678"
        profile = analyze_csv(csv_content)
        assert len(profile.pii_candidates) >= 2

    def test_csv_entity_hints(self):
        csv_content = "employee_id,employee_name,salary\n1,Test,1000"
        profile = analyze_csv(csv_content)
        assert "employee" in profile.entity_hints

    def test_csv_fk_candidates(self):
        csv_content = "order_id,customer_id,amount\n1,100,500\n2,101,600"
        profile = analyze_csv(csv_content)
        assert len(profile.fk_candidates) >= 1

    def test_bytes_input(self):
        csv_bytes = b"col1,col2\nval1,val2"
        profile = analyze_csv(csv_bytes)
        assert profile.row_count == 1


class TestAnalyzeJson:
    def test_basic_json_array(self):
        json_content = '[{"name": "Alice", "age": 30}, {"name": "Bob", "age": 25}]'
        profile = analyze_json(json_content)
        assert profile.row_count == 2
        assert len(profile.columns) == 2

    def test_wrapped_json(self):
        json_content = '{"data": [{"id": 1, "value": "test"}]}'
        profile = analyze_json(json_content)
        assert profile.row_count == 1

    def test_single_object(self):
        json_content = '{"name": "test", "value": 42}'
        profile = analyze_json(json_content)
        assert profile.row_count == 1

    def test_empty_json(self):
        profile = analyze_json("[]")
        assert profile.row_count == 0


class TestDataProfile:
    def test_to_dict(self):
        profile = DataProfile(
            columns=[ColumnProfile(name="test", dtype="string")],
            row_count=10,
            entity_hints=["customer"],
            pii_candidates=[{"column": "email", "pii_type": "email"}],
            fk_candidates=[],
            summary="test",
        )
        d = profile.to_dict()
        assert d["row_count"] == 10
        assert len(d["columns"]) == 1
        assert d["entity_hints"] == ["customer"]
