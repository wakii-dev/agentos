"""Portal v2 presentation snapshot bridge; tenant-scoped and idempotent."""
from __future__ import annotations

from fastapi import HTTPException

from services.runtime.ai.workflow_presentation import from_setup

from ._teams_helpers import _get_store, _get_tenant_id, _require_session
from .auth import Principal


def setup_presentation(session_id: str, principal: Principal) -> tuple[dict, dict]:
    store = _get_store()
    tenant_id = _get_tenant_id(principal)
    session = _require_session(session_id, tenant_id, store, actor=principal.username)
    presentation = from_setup(session.get("v2_setup"))
    if presentation is None:
        raise HTTPException(422, "Build the workflow before activation.")
    return session, presentation


def _workflow_store():
    """The RUNTIME store that owns ``workflows`` / ``workflow_presentations``.

    NOT ``_teams_helpers._get_store`` (the teams-SESSION store): that one has no
    ``_exec``/``_fetchone``/``_row``, so every snapshot read raised ``AttributeError`` and
    ``GET /v2/workflows/{id}`` 500'd right after a successful teach activation (E2E
    2026-10-18). Same resolver ``routes_workflows`` uses."""
    from .app import get_store

    return get_store()


def save_snapshot(session_id: str, workflow_id: str, principal: Principal, presentation: dict) -> None:
    """Retry-safe repair after activation; only the creating session's workflow is updated."""
    store = _workflow_store()
    with store._conn() as conn:
        result = store._exec(
            conn,
            "INSERT INTO workflow_presentations (workflow_id, tenant_id, activated_by_session, presentation_json) "
            "SELECT id, tenant_id, activated_by_session, ? FROM workflows "
            "WHERE id = ? AND tenant_id = ? AND activated_by_session = ? "
            "ON CONFLICT (workflow_id) DO NOTHING",
            (store._json(presentation), workflow_id, _get_tenant_id(principal), session_id),
        )
        if result.rowcount == 0:
            row = store._fetchone(
                conn,
                "SELECT presentation_json FROM workflow_presentations WHERE workflow_id = ? "
                "AND tenant_id = ? AND activated_by_session = ?",
                (workflow_id, _get_tenant_id(principal), session_id),
            )
            if row is None:
                raise RuntimeError("Activated workflow presentation was not persisted")


def legacy_presentation(workflow: dict, tenant_id: str) -> dict | None:
    """Read-only fallback for workflows activated before the snapshot column existed."""
    session_id = workflow.get("activated_by_session")
    if not session_id:
        return None
    from .teams_session_store import get_teams_session_store

    session = get_teams_session_store().get_scoped(session_id, tenant_id)
    return from_setup(session.get("v2_setup")) if session else None


def stored_presentation(workflow_id: str, tenant_id: str) -> dict | None:
    """Read the snapshot with the same tenant predicate as the workflow detail route."""
    store = _workflow_store()
    with store._conn() as conn:
        row = store._fetchone(
            conn, "SELECT presentation_json FROM workflow_presentations WHERE workflow_id = ? AND tenant_id = ?",
            (workflow_id, tenant_id),
        )
    if row is None:
        return None
    value = store._row(row, json_cols=["presentation_json"]).get("presentation")
    return value if isinstance(value, dict) else None
