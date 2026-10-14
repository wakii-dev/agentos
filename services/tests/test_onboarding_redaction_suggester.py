"""Tests for onboarding redaction suggester."""
import pytest

from services.runtime.onboarding.redaction_suggester import suggest_redaction, RedactionPolicySuggestion


class TestSuggestRedaction:
    def _profile(self, pii_candidates=None):
        return {
            "columns": [
                {"name": "email", "dtype": "string", "pii_type": "email"},
                {"name": "phone", "dtype": "string", "pii_type": "phone"},
                {"name": "amount", "dtype": "float", "pii_type": None},
            ],
            "pii_candidates": pii_candidates or [
                {"column": "email", "pii_type": "email"},
                {"column": "phone", "pii_type": "phone"},
            ],
        }

    def test_basic_suggestion(self):
        result = suggest_redaction(self._profile())
        assert len(result.policies) == 2

    def test_email_policy(self):
        result = suggest_redaction(self._profile())
        email_policy = next((p for p in result.policies if p.pii_type == "email"), None)
        assert email_policy is not None
        assert email_policy.strategy == "regex_replace"
        assert "EMAIL" in email_policy.replacement

    def test_phone_policy(self):
        result = suggest_redaction(self._profile())
        phone_policy = next((p for p in result.policies if p.pii_type == "phone"), None)
        assert phone_policy is not None
        assert "PHONE" in phone_policy.replacement

    def test_hr_vertical_policies(self):
        result = suggest_redaction(self._profile(), vertical="hr")
        assert len(result.vertical_policies) > 0
        features = [p["feature"] for p in result.vertical_policies]
        assert "r7_salary_numeric" in features

    def test_finance_vertical_policies(self):
        result = suggest_redaction(self._profile(), vertical="finance")
        assert len(result.vertical_policies) > 0

    def test_no_pii(self):
        profile = {"columns": [], "pii_candidates": []}
        result = suggest_redaction(profile)
        assert len(result.policies) == 0

    def test_to_dict(self):
        result = suggest_redaction(self._profile(), vertical="hr")
        d = result.to_dict()
        assert "policies" in d
        assert "vertical_policies" in d
        assert "summary" in d

    def test_national_id_policy(self):
        profile = {"columns": [], "pii_candidates": [{"column": "cccd", "pii_type": "national_id"}]}
        result = suggest_redaction(profile)
        assert len(result.policies) == 1
        assert result.policies[0].pii_type == "national_id"

    def test_unknown_vertical(self):
        result = suggest_redaction(self._profile(), vertical="unknown")
        assert result.vertical_policies == []
