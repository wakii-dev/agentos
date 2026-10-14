"""Tests for onboarding review gate state machine."""
import pytest

from services.runtime.onboarding.review_gate import (
    ReviewGate, OnboardingSession, SessionState, VALID_TRANSITIONS,
)


class TestSessionState:
    def test_valid_transitions_defined(self):
        assert SessionState.CREATED in VALID_TRANSITIONS
        assert SessionState.APPROVED in VALID_TRANSITIONS

    def test_terminal_states_have_no_transitions(self):
        assert VALID_TRANSITIONS[SessionState.APPROVED] == []

    def test_rejected_allows_retry(self):
        assert SessionState.ANALYZING in VALID_TRANSITIONS[SessionState.REJECTED]


class TestOnboardingSession:
    def test_create(self):
        session = OnboardingSession(session_id="test1", tenant_id="t1")
        assert session.state == SessionState.CREATED

    def test_valid_transition(self):
        session = OnboardingSession(session_id="test1", tenant_id="t1")
        assert session.transition(SessionState.ANALYZING, actor="user1") is True
        assert session.state == SessionState.ANALYZING

    def test_invalid_transition(self):
        session = OnboardingSession(session_id="test1", tenant_id="t1")
        assert session.transition(SessionState.APPROVED, actor="user1") is False
        assert session.state == SessionState.CREATED

    def test_audit_log(self):
        session = OnboardingSession(session_id="test1", tenant_id="t1")
        session.transition(SessionState.ANALYZING, actor="user1", reason="start")
        assert len(session.audit_log) == 1
        assert session.audit_log[0].from_state == "created"
        assert session.audit_log[0].to_state == "analyzing"
        assert session.audit_log[0].actor == "user1"

    def test_full_happy_path(self):
        session = OnboardingSession(session_id="test1", tenant_id="t1")
        assert session.transition(SessionState.ANALYZING) is True
        assert session.transition(SessionState.SUGGESTED) is True
        assert session.transition(SessionState.DRAFT) is True
        assert session.transition(SessionState.REVIEW_PENDING) is True
        assert session.transition(SessionState.APPROVED, actor="admin") is True
        assert session.state == SessionState.APPROVED

    def test_reject_and_retry(self):
        session = OnboardingSession(session_id="test1", tenant_id="t1")
        session.transition(SessionState.ANALYZING)
        session.transition(SessionState.SUGGESTED)
        session.transition(SessionState.DRAFT)
        session.transition(SessionState.REVIEW_PENDING)
        session.transition(SessionState.REJECTED, actor="admin")
        assert session.state == SessionState.REJECTED
        # Can retry
        assert session.transition(SessionState.ANALYZING) is True

    def test_to_dict(self):
        session = OnboardingSession(session_id="test1", tenant_id="t1")
        session.transition(SessionState.ANALYZING)
        d = session.to_dict()
        assert d["session_id"] == "test1"
        assert d["state"] == "analyzing"
        assert len(d["audit_log"]) == 1


class TestReviewGate:
    def test_create_session(self):
        gate = ReviewGate()
        session = gate.create_session("s1", "tenant1")
        assert session.session_id == "s1"
        assert session.tenant_id == "tenant1"

    def test_get_session(self):
        gate = ReviewGate()
        gate.create_session("s1", "tenant1")
        assert gate.get_session("s1") is not None
        assert gate.get_session("nonexistent") is None

    def test_transition(self):
        gate = ReviewGate()
        gate.create_session("s1", "tenant1")
        assert gate.transition("s1", SessionState.ANALYZING) is True

    def test_approve(self):
        gate = ReviewGate()
        gate.create_session("s1", "tenant1")
        gate.transition("s1", SessionState.ANALYZING)
        gate.transition("s1", SessionState.SUGGESTED)
        gate.transition("s1", SessionState.DRAFT)
        gate.transition("s1", SessionState.REVIEW_PENDING)
        assert gate.approve("s1", actor="admin") is True
        assert gate.get_session("s1").state == SessionState.APPROVED

    def test_reject(self):
        gate = ReviewGate()
        gate.create_session("s1", "tenant1")
        gate.transition("s1", SessionState.ANALYZING)
        gate.transition("s1", SessionState.SUGGESTED)
        gate.transition("s1", SessionState.DRAFT)
        gate.transition("s1", SessionState.REVIEW_PENDING)
        assert gate.reject("s1", actor="admin", reason="needs work") is True
        assert gate.get_session("s1").state == SessionState.REJECTED

    def test_review_queue(self):
        gate = ReviewGate()
        gate.create_session("s1", "tenant1")
        gate.create_session("s2", "tenant1")
        # Move s1 to review_pending
        gate.transition("s1", SessionState.ANALYZING)
        gate.transition("s1", SessionState.SUGGESTED)
        gate.transition("s1", SessionState.DRAFT)
        gate.transition("s1", SessionState.REVIEW_PENDING)
        queue = gate.list_review_queue()
        assert len(queue) == 1
        assert queue[0].session_id == "s1"

    def test_review_queue_tenant_filter(self):
        gate = ReviewGate()
        gate.create_session("s1", "t1")
        gate.create_session("s2", "t2")
        for sid in ("s1", "s2"):
            gate.transition(sid, SessionState.ANALYZING)
            gate.transition(sid, SessionState.SUGGESTED)
            gate.transition(sid, SessionState.DRAFT)
            gate.transition(sid, SessionState.REVIEW_PENDING)
        queue = gate.list_review_queue(tenant_id="t1")
        assert len(queue) == 1
        assert queue[0].tenant_id == "t1"
