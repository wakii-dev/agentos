"""(teach session, step) → recording bindings (spec ``tax-reconciliation-onboarding``
R-4 / G-3). Table: ``migrations/teach_step_recordings.py``.

Harness mapping (rules §0): **Context** — the explicit key that ties a recording
made on a person's machine to the step of the Dạy việc draft it was made for.
Before this, Cowork filed a recording under the extension's capture id as
``team_session_id`` and the proposal binding matched on that column, so a
machine recording could never meet its step. Binding by an explicit
``(teach_session_id, step_key)`` pair replaces the guess with a key; one
recording may back several steps (same portal, different params).

Every function takes the caller's tenant and filters by it — the tenant is an
isolation boundary, never something a request body may name.
"""
from __future__ import annotations

from typing import Any


class StepRecordingError(ValueError):
    """A binding request that cannot be honoured. ``reason`` is a bounded code."""

    def __init__(self, reason: str, message: str) -> None:
        self.reason = reason
        super().__init__(message)


def recording_in_tenant(store: Any, connection: Any, *, tenant_id: str,
                        recording_id: str) -> dict | None:
    row = store._fetchone(  # noqa: SLF001
        connection,
        "SELECT id, status FROM skill_recordings WHERE id = ? AND tenant_id = ?",
        (recording_id, tenant_id))
    return dict(row) if row else None


def bind(store: Any, connection: Any, *, tenant_id: str, teach_session_id: str,
         step_key: str, recording_id: str, actor: str, recorded_here: bool) -> dict:
    """Point ``step_key`` of the session at ``recording_id`` (replaces a prior one)."""
    store._exec(  # noqa: SLF001
        connection,
        "INSERT INTO teach_step_recordings (tenant_id, teach_session_id, step_key, "
        "recording_id, recorded_here, bound_by, bound_at) VALUES (?,?,?,?,?,?,NOW()) "
        "ON CONFLICT (tenant_id, teach_session_id, step_key) DO UPDATE SET "
        "recording_id = EXCLUDED.recording_id, recorded_here = EXCLUDED.recorded_here, "
        "bound_by = EXCLUDED.bound_by, bound_at = NOW()",
        (tenant_id, teach_session_id, step_key, recording_id, recorded_here, actor))
    return {"teach_session_id": teach_session_id, "step_key": step_key,
            "recording_id": recording_id, "recorded_here": recorded_here}


def list_for_session(store: Any, connection: Any, *, tenant_id: str,
                     teach_session_id: str) -> list[dict]:
    """Every bound step of a session, with what the step shows ("Đã ghi: N bước")."""
    rows = store._fetchall(  # noqa: SLF001
        connection,
        "SELECT b.step_key, b.recording_id, b.recorded_here, b.bound_at, r.name, "
        "r.version, r.status, r.target_url, r.recorded_at, r.effect, "
        "jsonb_array_length(r.recorded_steps) AS step_count "
        "FROM teach_step_recordings b JOIN skill_recordings r "
        "ON r.id = b.recording_id AND r.tenant_id = b.tenant_id "
        "WHERE b.tenant_id = ? AND b.teach_session_id = ? ORDER BY b.step_key",
        (tenant_id, teach_session_id))
    return [dict(row) for row in rows]


def bindings_for_session(store: Any, connection: Any, *, tenant_id: str,
                         teach_session_id: str) -> dict[str, str]:
    """``{step_key: recording_id}`` for a session — what proposal binding reads."""
    rows = store._fetchall(  # noqa: SLF001
        connection,
        "SELECT step_key, recording_id FROM teach_step_recordings "
        "WHERE tenant_id = ? AND teach_session_id = ?",
        (tenant_id, teach_session_id))
    return {dict(row)["step_key"]: dict(row)["recording_id"] for row in rows}


__all__ = [
    "StepRecordingError",
    "bind",
    "bindings_for_session",
    "list_for_session",
    "recording_in_tenant",
]
