"""Recording-scoped replay authority + login identity (spec recording-screenshot-evidence R-11).

Harness components: **Security** (which recording a step may replay, and which login
the replay reads) and **Governance** (the authority comes from the activated workflow
definition, never from run inputs).

Owner decision (B, 2026-11-12): a step may replay ``recording_id`` when

  (i)  the recording belongs to the run's tenant, and
  (ii) the RUNNING step's resolved skill spec names that ``recording_id`` in one of its
       browser-recording fetch ops.

It replaces the old rule "a recording is replayed only by the skill it was taught for"
(``skill_recordings.skill_id = skill_spec.skill_id``). That rule made a library skill
(``web_capture_by_recording@1.0.0``) unusable from a workflow: a ``skill_ref`` step keeps
the library id as ``skill_spec.skill_id``, while every recording hangs off a tenant
``skills`` row (FK).

Login identity: a replay reads its login session AS the recording's OWNER
(``skill_recordings.skill_id``) — the worker the teaching session was bound to at capture
(``routes_recording.recording_start``, bind-on-capture). The storage-state endpoint's
three gates (tenant = chain claim, session bound to that worker, BYOT ``on_behalf_of`` =
session owner) are therefore unchanged. For a self-taught skill the owner IS the spec's
skill id, so nothing moves. A recording without an owner (the provisional v2 lane) keeps
the spec's skill id, exactly as before.

A usage whose recording is owned by ANOTHER skill (a library usage) is "cross-skill": it
gets its session only from its own recording (``session_ref``) — never from a
worker-keyed fallback, because two usages of one library skill share no worker
identity that could tell their portals apart.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .operation_errors import OperationError


class RecordingNotAuthorizedError(OperationError):
    """The running step may not replay this recording (R-11). DETERMINISTIC: another
    tenant's recording, or one the step's definition does not name, stays refused on
    every retry — ``OperationError`` makes ``workflow._is_deterministic_spec_error`` mark
    it ``non_retryable`` (same class of failure as ``SessionNotBoundError``)."""

    def __init__(self, message: str, *, recording_id: str | None = None,
                 op_id: str | None = None) -> None:
        self.recording_id = recording_id
        super().__init__(message, op_id=op_id, kind="fetch")


@dataclass(frozen=True)
class RecordingGrant:
    """What the running step may replay and as whom it reads the login."""

    recording_id: str
    worker_id: str | None      # login identity: recording owner, else the spec's skill id
    session_ref: str | None    # the recording's own live (non-revoked) login session
    self_owned: bool           # owner is the running skill (or none) → legacy fallbacks OK


def is_browser_recording_op(op: Any) -> bool:
    params = op.get("params") if isinstance(op, dict) else None
    return (isinstance(params, dict) and op.get("kind") == "fetch"
            and params.get("source") == "recording"
            and params.get("access_method") == "browser_recording")


def step_recording_ids(skill_spec: Any) -> list[str]:
    """Real (taught, non-pending) recording ids the spec's browser-recording fetch ops
    name — the ONLY recordings a step running this spec may replay (R-11 ii)."""
    from .ai.operation_synthesizer import is_pending_recording

    out: list[str] = []
    ops = skill_spec.get("operations") if isinstance(skill_spec, dict) else None
    for op in ops or []:
        rid = (op.get("params") or {}).get("recording_id") if is_browser_recording_op(op) else None
        if isinstance(rid, str) and rid and not is_pending_recording(rid) and rid not in out:
            out.append(rid)
    return out


def recording_usages(definition: Any) -> list[tuple[str, str]]:
    """``[(spec skill_id, recording_id)]`` for every step × named recording — one entry
    per USAGE (two steps of one library skill with two recordings ⇒ two entries)."""
    out: list[tuple[str, str]] = []
    steps = definition.get("steps") if isinstance(definition, dict) else None
    for step in steps or []:
        config = step.get("config") if isinstance(step, dict) else None
        spec = config.get("skill_spec") if isinstance(config, dict) else None
        sid = spec.get("skill_id") if isinstance(spec, dict) else None
        if sid:
            out += [(str(sid), rid) for rid in step_recording_ids(spec)
                    if (str(sid), rid) not in out]
    return out


def recording_rows(store, conn, recording_ids: list[str], tenant_id: str) -> dict[str, dict]:
    """``{recording_id: {owner, session_ref}}`` for the tenant's recordings among
    ``recording_ids``; ``session_ref`` only when it resolves to a non-revoked session row
    (same rule as ``session_binding_resolver.collect_recording_session_keys``)."""
    if not recording_ids:
        return {}
    rows = store._fetchall(  # noqa: SLF001 - runtime store boundary
        conn,
        "SELECT ar.id, ar.skill_id AS owner, CASE WHEN s.key IS NOT NULL "
        "AND COALESCE(s.revoked, FALSE) = FALSE THEN ar.session_ref END AS session_ref "
        "FROM skill_recordings ar LEFT JOIN sessions s ON s.key = ar.session_ref "
        "WHERE ar.id = ANY(?) AND ar.tenant_id = ?",
        (list(recording_ids), tenant_id))
    return {str(r["id"]): {"owner": r["owner"], "session_ref": r["session_ref"]}
            for r in (dict(x) for x in rows)}


def grant_for(spec_skill_id: str | None, recording_id: str, row: dict | None) -> RecordingGrant:
    """The grant of one usage given its recording row (``None`` = row unknown)."""
    owner = (row or {}).get("owner") or None
    return RecordingGrant(
        recording_id=recording_id, worker_id=owner or spec_skill_id,
        session_ref=(row or {}).get("session_ref") or None,
        self_owned=owner is None or owner == spec_skill_id)


def authorize_recording_replay(store, *, recording_id: str, tenant_id: str | None,
                               skill_spec: Any, op_id: str | None = None) -> RecordingGrant:
    """THE replay gate (R-11): refuse unless the running step names ``recording_id`` and
    the recording belongs to the run's tenant. Fail loud with the reason."""
    spec_sid = (skill_spec or {}).get("skill_id") if isinstance(skill_spec, dict) else None
    if recording_id not in step_recording_ids(skill_spec):
        raise RecordingNotAuthorizedError(
            f"recording {recording_id!r} is not named by the running step's skill "
            f"{spec_sid!r} — a step may only replay the recordings its definition declares",
            recording_id=recording_id, op_id=op_id)
    if not all(hasattr(store, name) for name in ("_conn", "_fetchall")):
        # Lightweight unit/test adapters carry no recording rows (same carve-out as
        # recording_fetch._resolved_recording_params). The tenant is still enforced
        # where the recording is loaded (BrowserWorker._fetch_via_recording).
        return grant_for(spec_sid, recording_id, None)
    if not tenant_id:
        raise RecordingNotAuthorizedError(
            f"recording {recording_id!r}: the run carries no tenant — cannot scope the "
            "replay", recording_id=recording_id, op_id=op_id)
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        row = recording_rows(store, conn, [recording_id], tenant_id).get(recording_id)
    if row is None:
        raise RecordingNotAuthorizedError(
            f"recording {recording_id!r} does not belong to the run's tenant {tenant_id!r}",
            recording_id=recording_id, op_id=op_id)
    return grant_for(spec_sid, recording_id, row)


__all__ = [
    "RecordingGrant", "RecordingNotAuthorizedError", "authorize_recording_replay",
    "grant_for", "is_browser_recording_op", "recording_rows", "recording_usages",
    "step_recording_ids",
]
