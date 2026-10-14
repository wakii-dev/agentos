"""Re-exports for routes_teams.py — delegates to focused modules.

Rate limiting: _teams_rate_limit.py (Redis-backed + in-memory fallback)
Session/tenant/audit: _teams_session.py
"""
from __future__ import annotations

# Rate limiting
from ._teams_rate_limit import check_tenant_limit, _reset_rate_limits  # noqa: F401

# Session, tenant, SSE, audit helpers
from ._teams_session import (  # noqa: F401
    SSE_TOPIC_PREFIX,
    get_tenant_id as _get_tenant_id,
    get_store as _get_store,
    require_session as _require_session,
    emit_sse as _emit_sse,
    get_directive_history as _get_directive_history,
    record_audit as _record_audit,
)


def _reset_directive_history():
    from ._teams_session import get_directive_history
    get_directive_history._instance = None


def _reset_audit() -> None:
    try:
        from services.runtime.ai.ai_team_audit import _reset_audit_events
        _reset_audit_events()
    except Exception:
        pass


def _reset_activate_store() -> None:
    try:
        from services.runtime.ai.activate_flow import _reset_activated_workflows
        _reset_activated_workflows()
    except Exception:
        pass
