"""Tests for HR Performance domain pack."""
import pytest

from services.domain.hr_performance.core import HRPerformanceConfig
from services.domain.hr_performance.detectors import (
    detect_incomplete_reviews,
    detect_rating_anomalies,
)
from services.domain.hr_performance.transformers import normalize_reviews
from services.domain.hr_performance.reports import generate_performance_report


class TestHRPerformanceConfig:
    def test_default_config(self):
        cfg = HRPerformanceConfig()
        assert cfg.chain_id == "hr_performance"
        assert cfg.domain == "hr"
        rules = cfg.get_rules()
        assert rules["rating_scale_max"] == 5
        assert rules["min_goals_required"] == 3


class TestRatingAnomalies:
    def test_no_anomalies(self):
        reviews = [
            {"employee_id": f"E{i:03d}", "manager_id": "M001", "manager_rating": r}
            for i, r in enumerate([3, 4, 5, 3, 4], 1)
        ]
        result = detect_rating_anomalies(reviews)
        assert result.flagged_count == 0

    def test_all_max_ratings(self):
        reviews = [
            {"employee_id": f"E{i:03d}", "manager_id": "M001", "manager_rating": 5}
            for i in range(1, 6)
        ]
        result = detect_rating_anomalies(reviews)
        assert result.flagged_count == 1
        assert result.issues[0]["issue_type"] == "all_max_ratings"

    def test_all_min_ratings(self):
        reviews = [
            {"employee_id": f"E{i:03d}", "manager_id": "M001", "manager_rating": 1}
            for i in range(1, 5)
        ]
        result = detect_rating_anomalies(reviews)
        assert result.flagged_count == 1
        assert result.issues[0]["issue_type"] == "all_min_ratings"

    def test_small_team_not_flagged(self):
        # Less than 3 reviews — not enough data to flag
        reviews = [
            {"employee_id": "E001", "manager_id": "M001", "manager_rating": 5},
            {"employee_id": "E002", "manager_id": "M001", "manager_rating": 5},
        ]
        result = detect_rating_anomalies(reviews)
        assert result.flagged_count == 0


class TestIncompleteReviews:
    def test_complete_reviews(self):
        reviews = [
            {"employee_id": "E001", "goals_count": 5, "peer_review_count": 3},
        ]
        result = detect_incomplete_reviews(reviews)
        assert result.flagged_count == 0

    def test_insufficient_goals(self):
        reviews = [
            {"employee_id": "E001", "goals_count": 1, "peer_review_count": 3},
        ]
        result = detect_incomplete_reviews(reviews)
        assert result.flagged_count == 1
        assert "insufficient_goals" in result.issues[0]["flags"]

    def test_insufficient_peer_reviews(self):
        reviews = [
            {"employee_id": "E001", "goals_count": 5, "peer_review_count": 0},
        ]
        result = detect_incomplete_reviews(reviews)
        assert result.flagged_count == 1
        assert "insufficient_peer_reviews" in result.issues[0]["flags"]


class TestTransformers:
    def test_normalize_reviews(self):
        raw = [{"ma_nv": "E001", "diem_ql": 4, "so_muc_tieu": 5}]
        cmap = {"employee_id": "ma_nv", "manager_rating": "diem_ql", "goals_count": "so_muc_tieu"}
        result = normalize_reviews(raw, column_map=cmap)
        assert result[0]["employee_id"] == "E001"
        assert result[0]["manager_rating"] == 4


class TestReports:
    def test_generate_performance_report(self):
        from services.domain.hr_performance.detectors import PerformanceReviewResult

        results = [
            PerformanceReviewResult(
                issues=[{"manager_id": "M001", "issue_type": "all_max_ratings", "count": 5}],
                total_reviews=20,
                flagged_count=1,
            )
        ]
        report = generate_performance_report(results, period="2026-H1")
        assert report["report_type"] == "hr.performance_review"
        assert report["total_issues"] == 1
        assert report["issues_by_type"]["all_max_ratings"] == 1
