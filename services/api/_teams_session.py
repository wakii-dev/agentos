"""Session, tenant, and SSE helpers for routes_teams.py."""
from __future__ import annotations

from fastapi import HTTPException

from .auth import Principal, tenant_of
from .teams_session_store import TeamsSessionStore, get_teams_session_store

SSE_TOPIC_PREFIX = "teams:"


def get_tenant_id(p: Principal) -> str:
    # Stage 3H: fail-closed chain-based tenant (no username fallback).
    return tenant_of(p)


def get_store() -> TeamsSessionStore:
    return get_teams_session_store()


def require_session(session_id: str, tenant_id: str, store: TeamsSessionStore, *,
                    actor: str | None = None, is_admin: bool = False) -> dict:
    """Resolve a team session, enforcing tenant and (when known) per-user ownership.

    Stage: team_sessions historically scoped by tenant only — any tenant member
    who knew a session_id could read/mutate it. We now also enforce owner: if the
    session carries an `owner` and a verified `actor` is provided, they must match
    (403 otherwise). Legacy sessions without an `owner` stay tenant-scoped for
    backward compatibility.

    ``is_admin`` (platform.admin) bypasses BOTH the tenant and owner gate so a
    platform admin can VIEW any draft across every tenant + user for oversight —
    parity with the runs/workflows surfaces (admin cross-tenant) and the drafts
    ``list_all`` path. Callers pass it ONLY on read endpoints; mutations stay
    owner-scoped (admin oversight is read, not cross-tenant write). A missing
    session is still 404 for everyone.
    """
    sess = store.get(session_id)
    if sess is None:
        raise HTTPException(404, "session not found")
    if is_admin:
        return sess
    if sess["tenant_id"] != tenant_id:
        raise HTTPException(403, "access denied")
    owner = sess.get("owner")
    if actor is not None and owner and owner != actor:
        raise HTTPException(403, "access denied")
    return sess


def emit_sse(session_id: str, event: str, data: dict) -> None:
    from .sse_bus import sse_bus
    try:
        sse_bus.publish_sync(f"{SSE_TOPIC_PREFIX}{session_id}", event, data)
    except Exception:
        pass


def get_directive_history():
    """Lazy-init shared DirectiveHistory instance."""
    if not hasattr(get_directive_history, "_instance") or get_directive_history._instance is None:
        from services.runtime.ai.directive_history import DirectiveHistory
        get_directive_history._instance = DirectiveHistory()
    return get_directive_history._instance


def record_audit(tenant_id: str, session_id: str, p: Principal, action: str, phase: str, *, before_state: dict | None = None, after_state: dict | None = None) -> None:
    """Record audit event. Never fails the request."""
    import logging
    logger = logging.getLogger("agentops.api.routes_teams")
    try:
        from services.runtime.ai.ai_team_audit import record_audit_event
        record_audit_event(
            tenant_id=tenant_id, session_id=session_id,
            user_id=getattr(p, "username", ""),
            action=action, phase=phase,
            before_state=before_state, after_state=after_state,
        )
    except Exception as e:
        logger.warning("Audit event failed (non-blocking): %s", e)
