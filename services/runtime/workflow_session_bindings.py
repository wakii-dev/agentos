"""D4 — Workflow-scoped session + recording binding operations.

This module provides:
1. snapshot_bindings_on_activate — persist scoped bindings when a workflow is published
2. resolve_scoped_session — resolve session for a workflow's worker (run-start)
3. bind_draft_session — write a binding during the team wizard (teach flow)

All functions are fail-open with logging: a failure here MUST NOT break existing
run/activate paths. The legacy `session_worker_binding` global lookup remains as
fallback (with observability) until migration is complete.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("agentos.runtime.workflow_session_bindings")


def snapshot_bindings_on_activate(
    store: Any,
    *,
    workflow_id: str,
    tenant_id: str,
    session_id: str,
    recording_bindings: dict[str, str],
    bound_by: str = "",
) -> int:
    """Snapshot recording + session bindings into workflow scope at activation time.

    For each worker that has a taught recording (from recording_bindings) AND a live
    session (from session_worker_binding), write a row to workflow_session_bindings
    scoped to this workflow_id. This makes the published workflow independent of later
    re-teaches or other workflows reusing the same worker_id.

    Returns the number of bindings snapshotted.
    """
    if not recording_bindings or not workflow_id or not tenant_id:
        return 0

    from .session_vault import MACHINE_KEY_PREFIXES, PERSONAL_SESSION_KEY_SQL

    snapshotted = 0
    try:
        with store._conn() as c:
            for worker_id, recording_id in recording_bindings.items():
                if not worker_id or not recording_id:
                    continue

                # Find the session currently bound to this worker (newest-wins,
                # tenant-scoped, non-revoked) — same criteria as browser_recording_bindings.
                row = store._fetchone(
                    c,
                    "SELECT b.session_key FROM session_worker_binding b "
                    "JOIN sessions s ON s.key = b.session_key "
                    "WHERE b.worker_id = ? AND s.tenant_id = ? "
                    "AND COALESCE(s.revoked, FALSE) = FALSE "
                    f"AND {PERSONAL_SESSION_KEY_SQL} "  # never a machine credential
                    "ORDER BY b.bound_at DESC LIMIT 1",
                    (worker_id, tenant_id, MACHINE_KEY_PREFIXES),
                )
                if not row or not row.get("session_key"):
                    # Also try skill_recordings.session_ref as fallback.
                    row = store._fetchone(
                        c,
                        "SELECT session_ref AS session_key FROM skill_recordings "
                        "WHERE id = ? AND tenant_id = ? AND session_ref IS NOT NULL "
                        "ORDER BY recorded_at DESC LIMIT 1",
                        (recording_id, tenant_id),
                    )
                if not row or not row.get("session_key"):
                    logger.debug(
                        "snapshot_bindings: no live session for worker=%s recording=%s "
                        "in tenant=%s — skipping (will fall back to legacy at run)",
                        worker_id,
                        recording_id,
                        tenant_id,
                    )
                    continue

                session_key = row["session_key"]
                # Upsert: ON CONFLICT on the partial unique index for published scope.
                store._exec(
                    c,
                    "INSERT INTO workflow_session_bindings "
                    "(tenant_id, workflow_id, worker_id, recording_id, session_key, "
                    " scope, bound_by, bound_at) "
                    "VALUES (?, ?, ?, ?, ?, 'published', ?, NOW()) "
                    "ON CONFLICT (tenant_id, workflow_id, worker_id) "
                    "WHERE scope = 'published' AND workflow_id IS NOT NULL "
                    "DO UPDATE SET recording_id = EXCLUDED.recording_id, "
                    "  session_key = EXCLUDED.session_key, "
                    "  bound_by = EXCLUDED.bound_by, "
                    "  bound_at = EXCLUDED.bound_at, "
                    "  updated_at = NOW()",
                    (tenant_id, workflow_id, worker_id, recording_id, session_key, bound_by),
                )
                snapshotted += 1
    except Exception:
        logger.warning(
            "snapshot_bindings_on_activate failed for workflow=%s — "
            "legacy fallback will be used at run-start",
            workflow_id,
            exc_info=True,
        )
        return 0

    if snapshotted:
        logger.info(
            "Snapshot %d workflow-scoped binding(s) for workflow=%s tenant=%s",
            snapshotted,
            workflow_id,
            tenant_id,
        )
    return snapshotted


def bind_draft_session(
    store: Any,
    *,
    team_session_id: str,
    tenant_id: str,
    worker_id: str | None,
    recording_id: str,
    session_key: str | None,
    source_key: str | None = None,
    target_url: str | None = None,
    bound_by: str = "",
    fail_loud: bool = False,
) -> bool:
    """Write a draft-scoped binding during teach (team wizard).

    Called when a user teaches a recording inside the team wizard — persists the
    binding to draft scope so the team's trial run resolves the correct session
    even before activation.

    Returns True on success, False on failure (fail-open).
    """
    if not team_session_id or not tenant_id or not recording_id:
        return False
    if not worker_id and not source_key:
        return False
    try:
        with store._conn() as c:
            if source_key:
                conflict = (
                    "ON CONFLICT (tenant_id, team_session_id, source_key) "
                    "WHERE scope = 'draft' AND team_session_id IS NOT NULL "
                    "AND source_key IS NOT NULL "
                )
            else:
                conflict = (
                    "ON CONFLICT (tenant_id, team_session_id, worker_id) "
                    "WHERE scope = 'draft' AND team_session_id IS NOT NULL "
                )
            store._exec(
                c,
                "INSERT INTO workflow_session_bindings "
                "(tenant_id, team_session_id, worker_id, recording_id, session_key, "
                " source_key, target_url, scope, bound_by, bound_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'draft', ?, NOW()) "
                + conflict +
                "DO UPDATE SET recording_id = EXCLUDED.recording_id, "
                "  worker_id = COALESCE(EXCLUDED.worker_id, workflow_session_bindings.worker_id), "
                "  session_key = EXCLUDED.session_key, "
                "  target_url = EXCLUDED.target_url, "
                "  bound_by = EXCLUDED.bound_by, "
                "  bound_at = EXCLUDED.bound_at, "
                "  updated_at = NOW()",
                (tenant_id, team_session_id, worker_id, recording_id, session_key,
                 source_key, target_url, bound_by),
            )
        return True
    except Exception:
        logger.warning(
            "bind_draft_session failed for team_session=%s worker=%s — global fallback will be used",
            team_session_id,
            worker_id,
            exc_info=True,
        )
        if fail_loud:
            raise
        return False


def resolve_scoped_session(
    store: Any,
    *,
    workflow_id: str,
    worker_id: str,
    tenant_id: str,
) -> str | None:
    """Resolve the session_key for a workflow's worker from workflow-scoped bindings.

    Returns the session_key if a published-scope binding exists for this
    (workflow_id, worker_id, tenant_id) and the session is still live (not revoked).
    Returns None if no scoped binding exists (caller should fall back to legacy).
    """
    if not workflow_id or not worker_id or not tenant_id:
        return None
    try:
        with store._conn() as c:
            row = store._fetchone(
                c,
                "SELECT wsb.session_key FROM workflow_session_bindings wsb "
                "JOIN sessions s ON s.key = wsb.session_key "
                "WHERE wsb.workflow_id = ? AND wsb.worker_id = ? "
                "AND wsb.tenant_id = ? AND wsb.scope = 'published' "
                "AND COALESCE(s.revoked, FALSE) = FALSE "
                "ORDER BY wsb.bound_at DESC LIMIT 1",
                (workflow_id, worker_id, tenant_id),
            )
            if row and row.get("session_key"):
                return row["session_key"]
    except Exception:
        logger.debug(
            "resolve_scoped_session failed for workflow=%s worker=%s — will fall back to legacy",
            workflow_id,
            worker_id,
            exc_info=True,
        )
    return None


def resolve_scoped_recording(
    store: Any,
    *,
    workflow_id: str,
    worker_id: str,
    tenant_id: str,
) -> str | None:
    """Resolve the recording_id for a workflow's worker from workflow-scoped bindings.

    Returns the recording_id if a published-scope binding exists.
    Returns None if no scoped binding exists (caller should fall back to legacy).
    """
    if not workflow_id or not worker_id or not tenant_id:
        return None
    try:
        with store._conn() as c:
            row = store._fetchone(
                c,
                "SELECT recording_id FROM workflow_session_bindings "
                "WHERE workflow_id = ? AND worker_id = ? "
                "AND tenant_id = ? AND scope = 'published' "
                "ORDER BY bound_at DESC LIMIT 1",
                (workflow_id, worker_id, tenant_id),
            )
            if row and row.get("recording_id"):
                return row["recording_id"]
    except Exception:
        logger.debug(
            "resolve_scoped_recording failed for workflow=%s worker=%s — will fall back to legacy",
            workflow_id,
            worker_id,
            exc_info=True,
        )
    return None
