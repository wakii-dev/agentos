"""Canonical owner resolution + mutation for a session remediation.

Harness component: **Governance** (the authority set) + **Orchestration** (the atomic
re-point).

This is the ONE reverse reader of "what owns this login session?". Three tables answer
it, and every one of them is a real owner the runtime resolves a session through:

    skill_recordings.session_ref          → RecordingTarget
    workflow_session_bindings.session_key → Draft/PublishedWorkflowTarget (by ``scope``)
    session_worker_binding.session_key     → DirectWorkerTarget

``SessionVault.inherit_bindings`` writes the same three surfaces for the re-login sweep;
this module is its snapshot-driven counterpart — it must be per-row and verifiable
because the revoke has already deleted the worker bindings by the time the apply runs.

Every read takes ``FOR UPDATE`` row locks in ONE fixed order (recordings → workflow
bindings → worker bindings, each ordered by primary key) so two concurrent
revoke/apply transactions can never interleave into a deadlock or a partial re-point.
All SQL is parameterized; the only interpolated text is a fixed column name chosen from a
closed literal set.
"""
from __future__ import annotations

import logging

from .session_remediation import (
    DirectWorkerTarget,
    DraftWorkflowTarget,
    PublishedWorkflowTarget,
    RecordingTarget,
    normalize_targets,
)

logger = logging.getLogger("agentos.runtime.session_remediation_targets")


class TargetResolutionError(RuntimeError):
    """The owner set could not be resolved/mutated exactly — never guess, never patch."""


def resolve_targets(conn, *, session_key: str, tenant_id: str) -> tuple:
    """Lock and read every canonical owner of ``session_key`` in ``tenant_id``.

    Returns the order-normalized target set (possibly empty — a genuinely unbound
    session). Called INSIDE the revoke transaction, BEFORE the unbind.
    """
    targets: list = []
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, skill_id FROM skill_recordings "
            "WHERE session_ref = %s AND tenant_id = %s ORDER BY id FOR UPDATE",
            (session_key, tenant_id),
        )
        for row in cur.fetchall():
            targets.append(RecordingTarget(recording_id=_text(row, "id")))
        cur.execute(
            "SELECT id, scope, workflow_id, team_session_id, worker_id, recording_id "
            "FROM workflow_session_bindings "
            "WHERE session_key = %s AND tenant_id = %s ORDER BY id FOR UPDATE",
            (session_key, tenant_id),
        )
        for row in cur.fetchall():
            targets.append(_workflow_target(row))
        # session_worker_binding carries no tenant column (it is keyed by session_key
        # alone); the tenant scope is the session row the caller already locked.
        cur.execute(
            "SELECT worker_id, service_eligible, authorized_by, bound_by "
            "FROM session_worker_binding WHERE session_key = %s ORDER BY worker_id FOR UPDATE",
            (session_key,),
        )
        for row in cur.fetchall():
            targets.append(
                DirectWorkerTarget(
                    worker_id=_text(row, "worker_id"),
                    service_eligible=bool(_get(row, "service_eligible", 1)),
                    authorized_by=_opt(row, "authorized_by", 2),
                    bound_by=_opt(row, "bound_by", 3),
                )
            )
    if not targets:
        return ()
    return normalize_targets(targets)


def verify_targets_still_point_at_source(conn, targets, *, session_key: str, tenant_id: str) -> None:
    """Re-check (locked) that every SURVIVING owner row still points at the source.

    Recording + workflow rows survive a revoke, so a concurrent edit could have
    re-pointed one of them; re-pointing it again would silently steal a binding the owner
    no longer owns. Direct-worker rows were DELETED by the revoke and are reconstructed
    from the snapshot instead — they have nothing to re-check.

    Raises :class:`TargetResolutionError` on any mismatch (the caller maps that to
    ``409 REMEDIATION_STALE`` and rolls back).
    """
    with conn.cursor() as cur:
        for target in targets:
            if isinstance(target, RecordingTarget):
                cur.execute(
                    "SELECT 1 FROM skill_recordings WHERE id = %s AND session_ref = %s "
                    "AND tenant_id = %s FOR UPDATE",
                    (target.recording_id, session_key, tenant_id),
                )
                if cur.fetchone() is None:
                    raise TargetResolutionError(
                        f"recording {target.recording_id} no longer points at {session_key}"
                    )
            elif isinstance(target, (DraftWorkflowTarget, PublishedWorkflowTarget)):
                column, value = _workflow_key(target)
                cur.execute(
                    "SELECT 1 FROM workflow_session_bindings "
                    f"WHERE {column} = %s AND worker_id = %s AND scope = %s "
                    "AND session_key = %s AND tenant_id = %s FOR UPDATE",
                    (value, target.worker_id, target.workflow_scope, session_key, tenant_id),
                )
                if cur.fetchone() is None:
                    raise TargetResolutionError(
                        f"{target.workflow_scope} binding {value}/{target.worker_id} "
                        f"no longer points at {session_key}"
                    )


def repoint_targets(
    conn, targets, *, source_session_key: str, destination_session_key: str, tenant_id: str
) -> dict[str, int]:
    """Move every snapshot target from the source session onto the destination.

    Recording/workflow rows are UPDATEd row by row (rowcount asserted, so a silent
    zero-row update can never be reported as success). Direct-worker rows are
    RECONSTRUCTED from the snapshot — including ``service_eligible`` / ``authorized_by`` /
    ``bound_by``, so an owner's unattended-reuse delegation survives the repair.

    Returns ``{recordings, workflow_bindings, worker_bindings}``; raises
    :class:`TargetResolutionError` if any single mutation does not affect exactly one row.
    """
    counts = {"recordings": 0, "workflow_bindings": 0, "worker_bindings": 0}
    with conn.cursor() as cur:
        for target in targets:
            if isinstance(target, RecordingTarget):
                cur.execute(
                    "UPDATE skill_recordings SET session_ref = %s "
                    "WHERE id = %s AND session_ref = %s AND tenant_id = %s",
                    (destination_session_key, target.recording_id, source_session_key,
                     tenant_id),
                )
                _expect_one(cur.rowcount, f"recording {target.recording_id}")
                counts["recordings"] += 1
            elif isinstance(target, (DraftWorkflowTarget, PublishedWorkflowTarget)):
                column, value = _workflow_key(target)
                cur.execute(
                    "UPDATE workflow_session_bindings "
                    "SET session_key = %s, bound_at = NOW(), updated_at = NOW() "
                    f"WHERE {column} = %s AND worker_id = %s AND scope = %s "
                    "AND session_key = %s AND tenant_id = %s",
                    (destination_session_key, value, target.worker_id,
                     target.workflow_scope, source_session_key, tenant_id),
                )
                _expect_one(cur.rowcount, f"{target.workflow_scope} binding {value}")
                counts["workflow_bindings"] += 1
            else:
                cur.execute(
                    "INSERT INTO session_worker_binding "
                    "(session_key, worker_id, bound_by, bound_at, service_eligible, "
                    " authorized_by) VALUES (%s, %s, %s, NOW(), %s, %s) "
                    "ON CONFLICT (session_key, worker_id) DO UPDATE SET "
                    "bound_at = NOW(), bound_by = EXCLUDED.bound_by, "
                    "service_eligible = EXCLUDED.service_eligible, "
                    "authorized_by = EXCLUDED.authorized_by",
                    (destination_session_key, target.worker_id, target.bound_by,
                     target.service_eligible, target.authorized_by),
                )
                _expect_one(cur.rowcount, f"worker binding {target.worker_id}")
                counts["worker_bindings"] += 1
    return counts


def unbind_all(conn, *, session_key: str) -> list[str]:
    """Delete every global worker binding of ``session_key`` (the revoke's unbind half).

    Runs in the SAME transaction as the snapshot, so a snapshot failure leaves the
    bindings intact.
    """
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM session_worker_binding WHERE session_key = %s RETURNING worker_id",
            (session_key,),
        )
        return sorted(_text(row, "worker_id") for row in cur.fetchall())


# ── row helpers (tolerate dict_row and tuple cursors alike) ──────────────────

def _get(row, key: str, index: int):
    return row[key] if isinstance(row, dict) else row[index]


def _text(row, key: str, index: int = 0) -> str:
    return str(_get(row, key, index) or "")


def _opt(row, key: str, index: int) -> str | None:
    value = _get(row, key, index)
    return str(value) if value not in (None, "") else None


def _workflow_target(row):
    scope = _text(row, "scope", 1)
    workflow_id = _opt(row, "workflow_id", 2)
    team_session_id = _opt(row, "team_session_id", 3)
    worker_id = _text(row, "worker_id", 4)
    recording_id = _opt(row, "recording_id", 5)
    if scope == "draft":
        if not team_session_id:
            raise TargetResolutionError(
                f"draft workflow binding for worker {worker_id} has no team_session_id"
            )
        return DraftWorkflowTarget(
            team_session_id=team_session_id, worker_id=worker_id, recording_id=recording_id
        )
    if scope == "published":
        if not workflow_id:
            raise TargetResolutionError(
                f"published workflow binding for worker {worker_id} has no workflow_id"
            )
        return PublishedWorkflowTarget(
            workflow_id=workflow_id, worker_id=worker_id, recording_id=recording_id
        )
    raise TargetResolutionError(f"unknown workflow binding scope {scope!r}")


def _workflow_key(target) -> tuple[str, str]:
    """``(column, value)`` for a workflow target — a CLOSED literal column set."""
    if isinstance(target, DraftWorkflowTarget):
        return "team_session_id", target.team_session_id
    return "workflow_id", target.workflow_id


def _expect_one(rowcount: int | None, what: str) -> None:
    if (rowcount or 0) != 1:
        raise TargetResolutionError(f"{what}: expected exactly 1 row, affected {rowcount}")


__all__ = [
    "TargetResolutionError",
    "repoint_targets",
    "resolve_targets",
    "unbind_all",
    "verify_targets_still_point_at_source",
]
