"""Human review gate — state machine for onboarding sessions.

States: analyzing → suggested → draft → review_pending → approved | rejected
Audit-logs every transition. Per-tenant scoping.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

logger = logging.getLogger("agentops.onboarding.review_gate")


class SessionState(str, Enum):
    CREATED = "created"
    ANALYZING = "analyzing"
    SUGGESTED = "suggested"
    DRAFT = "draft"
    REVIEW_PENDING = "review_pending"
    APPROVED = "approved"
    REJECTED = "rejected"


# Valid transitions
VALID_TRANSITIONS: dict[SessionState, list[SessionState]] = {
    SessionState.CREATED: [SessionState.ANALYZING],
    SessionState.ANALYZING: [SessionState.SUGGESTED],
    SessionState.SUGGESTED: [SessionState.DRAFT],
    SessionState.DRAFT: [SessionState.REVIEW_PENDING],
    SessionState.REVIEW_PENDING: [SessionState.APPROVED, SessionState.REJECTED],
    SessionState.APPROVED: [],
    SessionState.REJECTED: [SessionState.ANALYZING],  # Allow retry
}


@dataclass
class AuditEntry:
    timestamp: float
    from_state: str
    to_state: str
    actor: str
    reason: str = ""


@dataclass
class OnboardingSession:
    session_id: str
    tenant_id: str
    state: SessionState = SessionState.CREATED
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    audit_log: list[AuditEntry] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)

    def transition(self, target: SessionState, actor: str = "system", reason: str = "") -> bool:
        """Attempt state transition. Returns True if successful."""
        valid_targets = VALID_TRANSITIONS.get(self.state, [])
        if target not in valid_targets:
            logger.warning(
                "Invalid transition %s → %s for session %s (valid: %s)",
                self.state.value, target.value, self.session_id, [s.value for s in valid_targets],
            )
            return False

        entry = AuditEntry(
            timestamp=time.time(),
            from_state=self.state.value,
            to_state=target.value,
            actor=actor,
            reason=reason,
        )
        self.audit_log.append(entry)
        self.state = target
        self.updated_at = time.time()
        logger.info("Session %s: %s → %s (actor=%s)", self.session_id, entry.from_state, entry.to_state, actor)
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "tenant_id": self.tenant_id,
            "state": self.state.value,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "audit_log": [
                {"timestamp": e.timestamp, "from_state": e.from_state,
                 "to_state": e.to_state, "actor": e.actor, "reason": e.reason}
                for e in self.audit_log
            ],
            "data": self.data,
        }


class ReviewGate:
    """In-memory session store with review gate logic."""

    def __init__(self) -> None:
        self._sessions: dict[str, OnboardingSession] = {}

    def create_session(self, session_id: str, tenant_id: str) -> OnboardingSession:
        session = OnboardingSession(session_id=session_id, tenant_id=tenant_id)
        self._sessions[session_id] = session
        return session

    def get_session(self, session_id: str) -> OnboardingSession | None:
        return self._sessions.get(session_id)

    def transition(self, session_id: str, target: SessionState, actor: str = "system", reason: str = "") -> bool:
        session = self._sessions.get(session_id)
        if not session:
            return False
        return session.transition(target, actor, reason)

    def list_review_queue(self, tenant_id: str | None = None) -> list[OnboardingSession]:
        """List sessions in review_pending state, optionally filtered by tenant."""
        return [
            s for s in self._sessions.values()
            if s.state == SessionState.REVIEW_PENDING
            and (tenant_id is None or s.tenant_id == tenant_id)
        ]

    def approve(self, session_id: str, actor: str, reason: str = "") -> bool:
        return self.transition(session_id, SessionState.APPROVED, actor, reason)

    def reject(self, session_id: str, actor: str, reason: str = "") -> bool:
        return self.transition(session_id, SessionState.REJECTED, actor, reason)
