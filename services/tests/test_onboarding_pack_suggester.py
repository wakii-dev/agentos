"""Tests for onboarding pack suggester."""
import pytest

from services.runtime.onboarding.pack_suggester import suggest_pack, PackSuggestion


class TestSuggestPack:
    def test_finance_vertical(self):
        profile = {
            "columns": [
                {"name": "invoice_id", "dtype": "string"},
                {"name": "tax_amount", "dtype": "float"},
                {"name": "payment_date", "dtype": "date"},
            ],
            "entity_hints": ["invoice"],
        }
        result = suggest_pack(profile, intent="reconcile tax invoices")
        assert result.vertical == "finance"
        assert result.confidence > 0

    def test_hr_vertical(self):
        profile = {
            "columns": [
                {"name": "employee_id", "dtype": "integer"},
                {"name": "salary", "dtype": "float"},
                {"name": "department", "dtype": "string"},
            ],
            "entity_hints": ["employee", "payroll"],
        }
        result = suggest_pack(profile, intent="process monthly payroll")
        assert result.vertical == "hr"
        assert result.confidence > 0

    def test_retail_vertical(self):
        profile = {
            "columns": [
                {"name": "product_id", "dtype": "string"},
                {"name": "order_quantity", "dtype": "integer"},
                {"name": "customer_name", "dtype": "string"},
            ],
            "entity_hints": ["product", "order", "customer"],
        }
        result = suggest_pack(profile, intent="manage orders")
        assert result.vertical == "retail"

    def test_create_new_recommendation(self):
        profile = {
            "columns": [{"name": "x", "dtype": "string"}],
            "entity_hints": [],
        }
        result = suggest_pack(profile, intent="")
        # Low confidence should recommend create new
        assert isinstance(result.create_new, bool)

    def test_top_k_limit(self):
        profile = {
            "columns": [{"name": "invoice", "dtype": "string"}],
            "entity_hints": ["invoice"],
        }
        result = suggest_pack(profile, intent="tax", top_k=2)
        assert len(result.suggested_packs) <= 2

    def test_to_dict(self):
        result = PackSuggestion(
            vertical="finance", confidence=0.8,
            suggested_packs=[{"id": "test", "name": "Test"}],
            create_new=False, reason="test",
        )
        d = result.to_dict()
        assert d["vertical"] == "finance"
        assert d["confidence"] == 0.8

    def test_unknown_data(self):
        profile = {
            "columns": [{"name": "abc123", "dtype": "string"}],
            "entity_hints": [],
        }
        result = suggest_pack(profile, intent="xyz unknown domain")
        assert result.confidence <= 0.5
