"""Who may USE a recording from a teach session — attach it to a step, test-replay it
(spec teach-recorded-workflow-e2e R-4 / R-6; review DEV-4).

Split out of ``routes_device_recordings`` (route-file size budget, rules §6.2). The owner
rule is the one ``routes_recording_versions.load_caller_recording`` applies for editing:
a provisional teach recording (``skill_id`` NULL) belongs to its teach session's owner,
answered 404 like ``routes_device_recordings._require_session`` so a recording id is
not an existence oracle.
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from ..runtime.devices import step_recordings


def require_recording(store: Any, connection: Any, *, tenant_id: str, recording_id: str,
                      actor: str) -> dict:
    """The recording row if the caller may use it, else 404.

    Owner of a provisional recording: its teach session's ``owner`` (the
    ``_teams_session.require_session`` rule — a legacy session without one stays
    tenant-scoped); when that session no longer exists, the person who recorded it
    (``recorded_by``) — an orphaned draft never becomes everyone's."""
    from .teams_session_store import get_teams_session_store

    row = step_recordings.recording_in_tenant(store, connection, tenant_id=tenant_id,
                                              recording_id=recording_id)
    if row is None:
        raise HTTPException(404, f"Không tìm thấy bản ghi {recording_id!r}.")
    if not row.get("skill_id") and row.get("team_session_id"):
        session = get_teams_session_store().get_scoped(row["team_session_id"], tenant_id)
        owner = ((session or {}).get("owner") if isinstance(session, dict)
                 else row.get("recorded_by"))
        if owner and owner != actor:
            raise HTTPException(404, f"Không tìm thấy bản ghi {recording_id!r}.")
    return row


__all__ = ["require_recording"]
