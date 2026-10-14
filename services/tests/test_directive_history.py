"""Tests for directive_history.py — undo stack and two-phase approval."""
from __future__ import annotations

import pytest

from services.runtime.ai.directive_history import DirectiveHistory


@pytest.fixture
def history():
    return DirectiveHistory()


@pytest.fixture
def sample_graphs():
    g0 = {"nodes": [{"id": "a"}], "edges": [], "parallel_groups": []}
    g1 = {"nodes": [{"id": "a"}, {"id": "b"}], "edges": [{"source": "a", "target": "b"}], "parallel_groups": []}
    g2 = {"nodes": [{"id": "a"}, {"id": "b"}, {"id": "c"}], "edges": [], "parallel_groups": []}
    return g0, g1, g2


class TestRecord:
    def test_record_grows_history(self, history, sample_graphs):
        g0, g1, _ = sample_graphs
        assert history.list_history("s1") == []

        history.record("s1", "d1", g0, g1, [{"type": "add_agent"}], "Added agent")
        entries = history.list_history("s1")
        assert len(entries) == 1
        assert entries[0]["directive_id"] == "d1"
        assert entries[0]["status"] == "pending"

    def test_multiple_records(self, history, sample_graphs):
        g0, g1, g2 = sample_graphs
        history.record("s1", "d1", g0, g1, [], "First")
        history.record("s1", "d2", g1, g2, [], "Second")
        assert len(history.list_history("s1")) == 2


class TestUndo:
    def test_undo_last(self, history, sample_graphs):
        g0, g1, g2 = sample_graphs
        history.record("s1", "d1", g0, g1, [], "First")
        history.record("s1", "d2", g1, g2, [], "Second")

        reverted = history.undo("s1")
        assert reverted == g1  # before_graph of d2
        assert len(history.list_history("s1")) == 1

    def test_undo_specific_id_most_recent(self, history, sample_graphs):
        g0, g1, _ = sample_graphs
        history.record("s1", "d1", g0, g1, [], "First")

        reverted = history.undo("s1", "d1")
        assert reverted == g0
        assert len(history.list_history("s1")) == 0

    def test_undo_non_recent_without_force_raises(self, history, sample_graphs):
        g0, g1, g2 = sample_graphs
        history.record("s1", "d1", g0, g1, [], "First")
        history.record("s1", "d2", g1, g2, [], "Second")

        with pytest.raises(ValueError, match="not the most recent"):
            history.undo("s1", "d1")

    def test_undo_non_recent_with_force(self, history, sample_graphs):
        g0, g1, g2 = sample_graphs
        history.record("s1", "d1", g0, g1, [], "First")
        history.record("s1", "d2", g1, g2, [], "Second")

        reverted = history.undo("s1", "d1", force=True)
        assert reverted == g0
        assert len(history.list_history("s1")) == 0

    def test_undo_empty_raises(self, history):
        with pytest.raises(ValueError, match="No history"):
            history.undo("s1")


class TestSessionIsolation:
    def test_two_sessions_independent(self, history, sample_graphs):
        g0, g1, g2 = sample_graphs
        history.record("s1", "d1", g0, g1, [], "Session 1")
        history.record("s2", "d2", g0, g2, [], "Session 2")

        assert len(history.list_history("s1")) == 1
        assert len(history.list_history("s2")) == 1
        assert history.list_history("s1")[0]["directive_id"] == "d1"
        assert history.list_history("s2")[0]["directive_id"] == "d2"


class TestGetPending:
    def test_returns_most_recent_pending(self, history, sample_graphs):
        g0, g1, g2 = sample_graphs
        history.record("s1", "d1", g0, g1, [{"type": "add_agent"}], "First")
        history.record("s1", "d2", g1, g2, [{"type": "reorder"}], "Second")

        pending = history.get_pending("s1")
        assert pending is not None
        assert pending["directive_id"] == "d2"

    def test_returns_none_when_all_approved(self, history, sample_graphs):
        g0, g1, _ = sample_graphs
        history.record("s1", "d1", g0, g1, [], "First")
        history.approve("s1", "d1")

        assert history.get_pending("s1") is None

    def test_returns_none_for_empty_session(self, history):
        assert history.get_pending("s1") is None


class TestApproveReject:
    def test_approve_changes_status(self, history, sample_graphs):
        g0, g1, _ = sample_graphs
        history.record("s1", "d1", g0, g1, [], "First")
        history.approve("s1", "d1")

        entries = history.list_history("s1")
        assert entries[0]["status"] == "approved"

    def test_reject_removes_entry(self, history, sample_graphs):
        g0, g1, _ = sample_graphs
        history.record("s1", "d1", g0, g1, [], "First")
        history.reject("s1", "d1")

        assert len(history.list_history("s1")) == 0

    def test_approve_nonexistent_raises(self, history):
        with pytest.raises(ValueError):
            history.approve("s1", "nonexistent")

    def test_reject_nonexistent_raises(self, history):
        with pytest.raises(ValueError):
            history.reject("s1", "nonexistent")
