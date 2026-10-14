"""Tests for HR Recruitment domain pack."""
import pytest

from services.domain.hr_recruitment.core import HRRecruitmentConfig
from services.domain.hr_recruitment.detectors import screen_candidates
from services.domain.hr_recruitment.transformers import normalize_candidates
from services.domain.hr_recruitment.reports import generate_screening_report


class TestHRRecruitmentConfig:
    def test_default_config(self):
        cfg = HRRecruitmentConfig()
        assert cfg.chain_id == "hr_recruitment"
        assert cfg.domain == "hr"
        rules = cfg.get_rules()
        assert rules["required_skills_match_pct"] == 60.0

    def test_custom_config(self):
        cfg = HRRecruitmentConfig(config={"extra": True})
        assert cfg.get_rules()["extra"] is True


class TestScreenCandidates:
    def test_all_pass(self):
        candidates = [
            {
                "candidate_id": "C001",
                "name": "Trần Thị Mẫu",
                "skills": ["python", "sql", "docker"],
                "experience_years": 5,
                "salary_expectation": 25_000_000,
            },
        ]
        result = screen_candidates(
            candidates,
            required_skills=["python", "sql"],
            min_experience=3,
            budget_max=30_000_000,
        )
        assert result.passed_count == 1
        assert result.flagged_count == 0

    def test_skills_gap(self):
        candidates = [
            {
                "candidate_id": "C001",
                "name": "Lê Văn Mẫu",
                "skills": ["java"],
                "experience_years": 5,
                "salary_expectation": 20_000_000,
            },
        ]
        result = screen_candidates(
            candidates,
            required_skills=["python", "sql", "docker"],
            min_experience=3,
            budget_max=30_000_000,
        )
        assert result.flagged_count == 1
        assert "skills_gap" in result.candidates[0]["flags"]

    def test_over_budget(self):
        candidates = [
            {
                "candidate_id": "C001",
                "name": "Phạm Mẫu",
                "skills": ["python", "sql"],
                "experience_years": 5,
                "salary_expectation": 50_000_000,
            },
        ]
        result = screen_candidates(
            candidates,
            required_skills=["python", "sql"],
            min_experience=3,
            budget_max=30_000_000,
        )
        assert "over_budget" in result.candidates[0]["flags"]

    def test_experience_shortfall(self):
        candidates = [
            {
                "candidate_id": "C001",
                "name": "Ngô Mẫu",
                "skills": ["python", "sql"],
                "experience_years": 1,
                "salary_expectation": 20_000_000,
            },
        ]
        result = screen_candidates(
            candidates,
            required_skills=["python", "sql"],
            min_experience=3,
            budget_max=30_000_000,
        )
        assert "experience_shortfall" in result.candidates[0]["flags"]


class TestTransformers:
    def test_normalize_candidates(self):
        raw = [{"id": "C001", "ten": "Mẫu", "ky_nang": "python,sql"}]
        cmap = {"candidate_id": "id", "name": "ten", "skills": "ky_nang"}
        result = normalize_candidates(raw, column_map=cmap)
        assert result[0]["candidate_id"] == "C001"
        assert result[0]["skills"] == ["python", "sql"]


class TestReports:
    def test_generate_screening_report(self):
        from services.domain.hr_recruitment.detectors import ScreeningResult

        result = ScreeningResult(
            candidates=[
                {"candidate_id": "C001", "status": "passed", "flags": []},
                {"candidate_id": "C002", "status": "flagged", "flags": ["skills_gap"]},
            ],
            total_screened=2,
            passed_count=1,
            flagged_count=1,
        )
        report = generate_screening_report(result, position="Senior Python Dev")
        assert report["report_type"] == "hr.recruitment_screening"
        assert report["pass_rate_pct"] == 50.0
