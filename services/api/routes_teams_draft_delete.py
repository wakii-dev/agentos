"""Status-aware team draft deletion and source-sample artifact cleanup."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from .auth import Principal, current_principal
from ._source_sample_cleanup import (
    delete_deactivated_with_sample_cleanup, delete_draft_with_sample_cleanup,
)
from ._teams_helpers import _get_store, _get_tenant_id, _record_audit, _require_session

delete_router = APIRouter(tags=["teams"])


def _resolve_active_wf(session_id: str, tenant_id: str) -> str | None:
    """Find the active workflow linked to a session when its blob lacks the ID."""
    from .app import get_store

    wf_store = get_store()
    with wf_store._conn() as connection:
        rows = wf_store._fetchall(
            connection,
            "SELECT id FROM workflows WHERE activated_by_session=%s AND tenant_id=%s "
            "AND status != 'archived'",
            (session_id, tenant_id),
        )
    ids = [(wf_store._row(row) or {}).get("id") for row in rows]
    if len(ids) > 1:
        raise HTTPException(500, "invariant: multiple active workflows for one session")
    return ids[0] if ids else None


@delete_router.delete("/{session_id}")
async def delete_draft(session_id: str, p: Principal = Depends(current_principal)) -> dict:
    """Deactivate an active team or delete its deactivated/draft session."""
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    sess = _require_session(session_id, tenant_id, store, actor=p.username, is_admin=p.is_admin)
    status = sess.get("status", "draft")

    if status == "activated":
        wf_id = (sess.get("activation") or {}).get("workflow_id") or _resolve_active_wf(
            session_id, tenant_id,
        )
        if wf_id:
            from ._workflow_lifecycle import archive_workflow

            await archive_workflow(wf_id, tenant_id=tenant_id)
        else:
            store.deactivate_if_exists(session_id, tenant_id)
        _record_audit(
            tenant_id, session_id, p, "deactivate", "activate",
            after_state={"workflow_id": wf_id},
        )
        return {"ok": True, "data": {
            "session_id": session_id, "action": "deactivated", "workflow_id": wf_id,
        }}

    if status == "deactivated":
        delete_deactivated_with_sample_cleanup(store, tenant_id, session_id, sess)
        _record_audit(tenant_id, session_id, p, "delete", "activate")
        return {"ok": True, "data": {
            "session_id": session_id, "action": "deleted", "workflow_id": None,
        }}

    delete_draft_with_sample_cleanup(store, tenant_id, session_id, sess)
    _record_audit(tenant_id, session_id, p, "delete", sess.get("phase") or "recruit")
    return {"ok": True, "data": {
        "session_id": session_id, "action": "deleted", "workflow_id": None,
    }}
