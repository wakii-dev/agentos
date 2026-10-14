"""Tests for WS 2.11 CASAN Diagnostic scoring."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.api.routes_diagnostic import (
    AnswerItem, ScoreRequest, _compute_scores, _load_questions,
)


class TestDiagnosticQuestions:
    def test_questions_load(self):
        data = _load_questions()
        assert data["version"] == "1.0"
        assert len(data["axes"]) == 8
        assert len(data["questions"]) == 40

    def test_all_axes_covered(self):
        data = _load_questions()
        axes_in_questions = {q["axis"] for q in data["questions"]}
        assert axes_in_questions == set(data["axes"])

    def test_five_questions_per_axis(self):
        data = _load_questions()
        from collections import Counter
        counts = Counter(q["axis"] for q in data["questions"])
        for axis in data["axes"]:
            assert counts[axis] == 5, f"{axis} has {counts[axis]} questions, expected 5"

    def test_question_ids_unique(self):
        data = _load_questions()
        ids = [q["id"] for q in data["questions"]]
        assert len(ids) == len(set(ids))

    def test_question_structure(self):
        data = _load_questions()
        for q in data["questions"]:
            assert "id" in q
            assert "axis" in q
            assert "text" in q
            assert "guidance" in q
            assert len(q["text"]) > 20


class TestDiagnosticScoring:
    def _all_answers(self, score: int) -> list[AnswerItem]:
        data = _load_questions()
        return [AnswerItem(question_id=q["id"], score=score) for q in data["questions"]]

    def test_all_ones(self):
        result = _compute_scores(self._all_answers(1))
        assert result.overall_score == 1.0
        assert result.overall_level == 1
        assert all(a.score == 1.0 for a in result.axis_scores)

    def test_all_fives(self):
        result = _compute_scores(self._all_answers(5))
        assert result.overall_score == 5.0
        assert result.overall_level == 5
        assert all(a.score == 5.0 for a in result.axis_scores)

    def test_all_threes(self):
        result = _compute_scores(self._all_answers(3))
        assert result.overall_score == 3.0
        assert result.overall_level == 3

    def test_mixed_scores(self):
        """Different scores per axis produce correct averages."""
        data = _load_questions()
        answers = []
        # Architecture: all 5, Data: all 2
        for q in data["questions"]:
            if q["axis"] == "Architecture":
                answers.append(AnswerItem(question_id=q["id"], score=5))
            elif q["axis"] == "Data":
                answers.append(AnswerItem(question_id=q["id"], score=2))
            else:
                answers.append(AnswerItem(question_id=q["id"], score=3))
        result = _compute_scores(answers)
        arch = next(a for a in result.axis_scores if a.axis == "Architecture")
        data_axis = next(a for a in result.axis_scores if a.axis == "Data")
        assert arch.score == 5.0
        assert data_axis.score == 2.0

    def test_partial_answers(self):
        """Scoring works with fewer than 40 answers."""
        answers = [AnswerItem(question_id="arch-01", score=4)]
        result = _compute_scores(answers)
        arch = next(a for a in result.axis_scores if a.axis == "Architecture")
        assert arch.score == 4.0

    def test_recommendations_generated(self):
        result = _compute_scores(self._all_answers(2))
        assert len(result.recommendations) > 0
        assert all(isinstance(r, str) for r in result.recommendations)

    def test_no_recommendations_at_level_5(self):
        result = _compute_scores(self._all_answers(5))
        assert len(result.recommendations) == 0

    def test_axis_scores_count(self):
        result = _compute_scores(self._all_answers(3))
        assert len(result.axis_scores) == 8

    def test_score_bounds(self):
        """Scores are always between 1 and 5."""
        result = _compute_scores(self._all_answers(1))
        for a in result.axis_scores:
            assert 1 <= a.score <= 5
            assert 1 <= a.level <= 5

    def test_unknown_question_id_ignored(self):
        answers = [AnswerItem(question_id="nonexistent-99", score=3)]
        result = _compute_scores(answers)
        # Should not crash; all axes get 0
        assert result.overall_score == 0.0
