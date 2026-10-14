"""In-memory team-session backend — TEST DOUBLE ONLY, and now test-tree only.

MR394 Stage 18 / Package 3B moved this out of ``services/api`` (it was
``services/api/_teams_session_memory.py``) because production must not be able to
reach an in-memory persistence path at all: the runtime selector that could return
it is gone and a non-PostgreSQL DSN now raises
``services.api._teams_session_backend.NonPostgresTeamsStoreError``.

The class body is unchanged, so the tests that need a dependency-free double keep
the behaviour they characterised — it mirrors the PostgreSQL store's observable
surface (``create_session``/``get``/``update``/``list_*``/``delete``/conditional
deactivate+delete) and applies the SAME shared verdict invariant. It does NOT
implement the Package 3B trial transitions or the compare-and-set: those are
PostgreSQL row-lock semantics and are proved only against real PostgreSQL.
"""
from __future__ import annotations

from typing import Any
from uuid import uuid4

from services.api._teams_session_verdict import (
    apply_trial_verdict_invariant as _apply_trial_verdict_invariant,
)


class InMemoryTeamsSessionStore:
    """In-memory session store for tests (no DB required)."""

    def __init__(self) -> None:
        self._sessions: dict[str, dict[str, Any]] = {}
        self._seq = 0

    def _touch(self, session_id: str) -> None:
        self._seq += 1
        self._sessions[session_id]["updated_at"] = self._seq

    def create_session(self, tenant_id: str, *, owner: str | None = None, name: str | None = None) -> str:
        session_id = f"ts_{uuid4().hex[:12]}"
        self._seq += 1
        self._sessions[session_id] = {
            "session_id": session_id,
            "tenant_id": tenant_id,
            "owner": owner,
            "name": name,
            "status": "draft",
            "phase": "recruit",
            "analysis": None,
            "team_proposal": None,
            "current_graph": None,
            "agent_specs": None,
            "uploaded_file_path": None,
            "uploaded_file_name": None,
            "uploaded_file_key": None,
            "uploaded_file_backend": None,
            # R-2 (Issue 2): the requirement text the user typed at step 1 (file
            # optional). Persisted for audit trace; default empty string.
            "typed_description": "",
            "created_at": self._seq,
        }
        self._touch(session_id)
        return session_id

    def get(self, session_id: str) -> dict[str, Any] | None:
        return self._sessions.get(session_id)

    def get_scoped(self, session_id: str, tenant_id: str) -> dict[str, Any] | None:
        """Tenant-scoped read (TD-0085) — mirrors the PostgreSQL owner: the blob IFF it
        belongs to ``tenant_id``, else ``None`` (cross-tenant is indistinguishable from
        missing)."""
        sess = self._sessions.get(session_id)
        if sess is None or sess.get("tenant_id") != tenant_id:
            return None
        return sess

    def update(self, session_id: str, **kwargs: Any) -> None:
        if session_id not in self._sessions:
            raise KeyError(f"Session {session_id} not found")
        _apply_trial_verdict_invariant(kwargs)
        self._sessions[session_id].update(kwargs)
        self._touch(session_id)

    def list_sessions(self, tenant_id: str) -> list[dict[str, Any]]:
        return [s for s in self._sessions.values() if s["tenant_id"] == tenant_id]

    def list_by_owner(self, tenant_id: str, owner: str, *,
                      limit: int | None = None, offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        """Drafts owned by ``owner`` within ``tenant_id``, newest-created first →
        ``(rows, total)``. ``total`` is the FULL post-filter count (all of this
        owner's drafts in this tenant); ``rows`` is the ``limit``/``offset`` slice
        (the whole list when ``limit`` is None). Mirrors the psql backend so the
        route is backend-agnostic."""
        matched = [s for s in self._sessions.values()
                   if s["tenant_id"] == tenant_id and s.get("owner") == owner]
        matched.sort(key=lambda s: s.get("created_at") or 0, reverse=True)
        total = len(matched)
        rows = matched[offset:] if limit is None else matched[offset:offset + limit]
        return rows, total

    def list_all(self, *, limit: int | None = None, offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        """ALL drafts across EVERY tenant + owner (platform.admin only), newest-created
        first → ``(rows, total)``. Mirrors :func:`list_by_owner` minus the scoping."""
        matched = sorted(self._sessions.values(), key=lambda s: s.get("created_at") or 0, reverse=True)
        total = len(matched)
        rows = matched[offset:] if limit is None else matched[offset:offset + limit]
        return rows, total

    def delete(self, session_id: str) -> bool:
        return self._sessions.pop(session_id, None) is not None

    def deactivate_if_exists(self, session_id: str, tenant_id: str) -> bool:
        """Tenant-scoped: move an existing session to ``deactivated`` + clear its
        activation. Missing session or wrong tenant → ``False`` (no raise). Used by
        the shared archive path where the session may already be gone."""
        sess = self._sessions.get(session_id)
        if sess is None or sess.get("tenant_id") != tenant_id:
            return False
        self.update(session_id, status="deactivated", activation=None)
        return True

    def delete_if_deactivated(self, session_id: str, tenant_id: str) -> bool:
        """Tenant-scoped hard-delete guarded by ``status == 'deactivated'`` — never
        nukes a session that was re-activated. Missing/other-tenant/other-status →
        ``False``."""
        sess = self._sessions.get(session_id)
        if (sess is None or sess.get("tenant_id") != tenant_id
                or sess.get("status") != "deactivated"):
            return False
        return self._sessions.pop(session_id, None) is not None

    def _reset(self) -> None:
        self._sessions.clear()
        self._seq = 0


__all__ = ["InMemoryTeamsSessionStore"]
