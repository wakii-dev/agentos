"""Engine route for draft-scoped recording download column sampling."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends

from ._recording_columns import read_recording_columns
from ._teams_helpers import _get_store as _get_teams_store
from ._teams_helpers import _get_tenant_id, _require_session
from .auth import Principal, require_permission
from .routes_recording import _get_store as _get_runtime_store

router = APIRouter(prefix="/v1/teams", tags=["recordings"])


@router.post("/{session_id}/recordings/{recording_id}/columns")
async def recording_columns(
    session_id: str,
    recording_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Read real downloaded artifacts after a successful recording test-run."""
    tenant_id = _get_tenant_id(p)
    _require_session(session_id, tenant_id, _get_teams_store(), actor=p.username)
    files = await asyncio.to_thread(
        read_recording_columns,
        _get_runtime_store(),
        tenant_id=tenant_id,
        session_id=session_id,
        recording_id=recording_id,
    )
    return {"files": files}


__all__ = ["recording_columns", "router"]
