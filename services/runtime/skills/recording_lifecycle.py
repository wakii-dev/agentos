"""Recording lifecycle (T-31): the real ``tested`` promotion, copy-on-write on an
active recording, and "the recording moved on" upgrade proposals.

Taught browser steps belong to a SKILL, never to a worker (``skill_recordings``,
``migrations/_core_ddl_workforce.py``). Three gaps the carried v2 code left open,
closed here at the generic tier so every writer inherits them:

1. **``tested`` was never set.** A green test-run only wrote ``test_result``; the
   status stayed ``draft`` forever, so "has this been proven?" had no durable
   answer. :func:`promote_tested` is called from the ONE place that persists a
   test-run result, so both the background and inline lanes promote identically.
2. **An active recording was edited in place.** A run pinned to it silently got
   different steps. :func:`copy_on_write` snapshots the frozen steps into
   ``skill_recording_versions`` and routes the edit into a NEW draft version
   instead — the active one keeps serving until the new one is promoted.
3. **Rollback / re-record did not propagate.** The owning skill (and every workflow
   pinning it) now receives an upgrade proposal through the SAME generic
   ``dependents.propose_upgrades`` the skill-publish path uses.
"""
from __future__ import annotations

import json
import logging
from typing import Any
from uuid import uuid4

from .dependents import propose_upgrades, skill_dependents
from .versioning import definition_hash

logger = logging.getLogger("agentos.runtime.skills.recording_lifecycle")

#: Statuses whose steps are FROZEN: an edit forks a new draft instead of mutating
#: the row. ``active`` is the recording a pinned run replays — changing it under a
#: run is the silent-wrong this module exists to prevent.
IMMUTABLE_STATUSES = ("active",)

#: Statuses a passed test-run may promote to ``tested``. Never from ``active``
#: (that would DEMOTE a live recording) and never from ``archived``.
PROMOTABLE_STATUSES = ("draft", "needs_rerecord")

_SUCCESS_STATES = ("success", "succeeded", "ok", "passed")


def _as_steps(value: Any) -> list:
    """``recorded_steps`` as a list, whether psycopg handed back JSONB or text."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return []
    return value if isinstance(value, list) else []


def _as_param_config(value: Any) -> Any:
    """``dynamic_param_config`` as stored — a typed v2 schema (dict) or a legacy v1
    list — decoded from text when needed; never silently reduced to ``[]`` (a fork
    that dropped a v2 schema would lose every type, bind and iterate key)."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return []
    return value if isinstance(value, (dict, list)) else []


def promote_tested(store, *, recording_id: str, tenant_id: str, result: dict,
                   actor: str = "") -> bool:
    """Promote a recording to ``tested`` when ``result`` says the test-run passed.

    Returns True when a row changed. Idempotent and monotonic: an already-``active``
    or ``tested`` recording is left alone, so re-running a test never demotes a live
    recording. Guarded by the status list in SQL, so two concurrent completions
    cannot both "promote".
    """
    status = str((result or {}).get("status") or "").lower()
    if status not in _SUCCESS_STATES:
        return False
    with store._conn() as c:
        cur = store._exec(
            c,
            "UPDATE skill_recordings SET status='tested', updated_at=NOW() "
            "WHERE id=%s AND tenant_id=%s AND status = ANY(%s)",
            (recording_id, tenant_id, list(PROMOTABLE_STATUSES)))
        changed = bool(getattr(cur, "rowcount", 0))
    if changed:
        store.audit(event_type="recording.tested", actor=actor, tenant_id=tenant_id,
                    payload={"recording_id": recording_id,
                             "invocation_id": (result or {}).get("invocation_id")})
    return changed


def snapshot_version(store, *, recording_id: str, tenant_id: str, actor: str = "") -> dict:
    """Freeze a recording's CURRENT steps into ``skill_recording_versions``.

    Idempotent per ``(recording_id, version)`` — the table's unique key — so a retry
    or a concurrent writer cannot create a second snapshot of the same version.
    """
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT id, version, recorded_steps FROM skill_recordings "
               "WHERE id=%s AND tenant_id=%s", (recording_id, tenant_id))
        if not row:
            return {}
        data = dict(row)
        steps = _as_steps(data.get("recorded_steps"))
        snapshot_id = f"recv_{uuid4().hex[:12]}"
        store._exec(
            c,
            "INSERT INTO skill_recording_versions (id, recording_id, tenant_id, "
            "version, steps_json, steps_hash, created_by) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (recording_id, version) DO NOTHING",
            (snapshot_id, recording_id, tenant_id, data["version"],
             store._json(steps), definition_hash(steps), actor))
    return {"recording_id": recording_id, "version": data["version"],
            "steps_hash": definition_hash(steps)}


def next_version(store, *, skill_id: str, tenant_id: str) -> int:
    """The next recording version for a skill (``uq_skill_recordings_skill_version``)."""
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT COALESCE(MAX(version),0) AS mv FROM skill_recordings "
               "WHERE skill_id=%s AND tenant_id=%s", (skill_id, tenant_id))
    return int(dict(row)["mv"] if row else 0) + 1


def copy_on_write(store, *, recording_id: str, tenant_id: str, actor: str,
                  steps: list | None = None,
                  session_phase_end: int | None = None,
                  effect: str | None = None,
                  param_config: dict | list | None = None) -> dict:
    """Fork an edit of a FROZEN recording into a new draft version.

    Returns ``{"copy_on_write": False, ...}`` when the recording is editable in
    place (any status outside :data:`IMMUTABLE_STATUSES`, or a provisional recording
    that has no owning skill yet) — the caller then performs its normal UPDATE.

    When the recording IS frozen: its current steps are snapshotted, a NEW ``draft``
    recording is inserted (``version = max+1``, ``parent_recording_id`` = the frozen
    row) carrying the edited steps, and the new id is returned. The active recording
    is left byte-for-byte untouched, so a pinned run keeps replaying what it was
    proven against. The fork's read/write ``effect`` (TD-0674) is the caller's value,
    else NULL (treated as write) — never inherited from the frozen parent. Its
    parameter schema is ``param_config`` when given (an edit of the schema itself,
    review MAP-3), else the parent's, carried as stored (v2 dict or v1 list).
    """
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT * FROM skill_recordings WHERE id=%s AND tenant_id=%s",
            (recording_id, tenant_id))
    if not row:
        return {}
    current = dict(row)
    if current.get("status") not in IMMUTABLE_STATUSES or not current.get("skill_id"):
        return {"copy_on_write": False, "recording_id": recording_id,
                "status": current.get("status")}

    skill_id = current["skill_id"]
    snapshot_version(store, recording_id=recording_id, tenant_id=tenant_id, actor=actor)
    new_steps = _as_steps(current.get("recorded_steps")) if steps is None else steps
    version = next_version(store, skill_id=skill_id, tenant_id=tenant_id)
    new_id = f"rec_{uuid4().hex[:12]}"
    phase_end = (current.get("session_phase_end")
                 if session_phase_end is None else session_phase_end)
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO skill_recordings (id, skill_id, tenant_id, name, version, "
            "current_version, recorded_steps, recorded_by, created_by, status, "
            "parent_recording_id, session_phase_end, session_ref, team_session_id, "
            "source_key, target_url, dynamic_param_config, effect) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'draft',%s,%s,%s,%s,%s,%s,%s,%s)",
            (new_id, skill_id, tenant_id, current.get("name") or "", version, version,
             store._json(new_steps), actor, actor, recording_id, phase_end,
             current.get("session_ref"), current.get("team_session_id"),
             current.get("source_key"), current.get("target_url"),
             store._json(_as_param_config(current.get("dynamic_param_config"))
                         if param_config is None else param_config), effect),
        )
    store.audit(event_type="recording.copy_on_write", actor=actor, tenant_id=tenant_id,
                payload={"recording_id": new_id, "parent_recording_id": recording_id,
                         "skill_id": skill_id, "version": version})
    return {"copy_on_write": True, "recording_id": new_id, "version": version,
            "parent_recording_id": recording_id, "skill_id": skill_id,
            "status": "draft"}


def propose_recording_upgrade(store, *, tenant_id: str, skill_id: str | None,
                              recording_id: str, from_version: Any, to_version: Any,
                              actor: str = "") -> list[dict]:
    """Offer the owning skill — and every workflow pinning it — the new recording.

    SDD §1.5: *"rollback/rerecord tạo đề nghị nâng cấp tương tự"*. Nothing
    auto-migrates: the dependent's owner decides, after a diff and a re-trial.
    A provisional recording (no owning skill yet) has no dependents, so there is
    nothing to offer and the call is a no-op.
    """
    if not skill_id:
        return []
    targets: list[tuple[str, str]] = [("skill", skill_id)]
    targets += [("workflow", dep["workflow_id"])
                for dep in skill_dependents(store, tenant_id, skill_id)]
    seen: list[tuple[str, str]] = []
    for target in targets:
        if target not in seen:
            seen.append(target)
    return propose_upgrades(
        store, tenant_id, dep_kind="recording", dep_id=recording_id,
        from_version=str(from_version), to_version=str(to_version),
        targets=seen, actor_sub=actor)


def next_provisional_version(store, connection, *, tenant_id: str, team_session_id: str,
                             source_key: str) -> int:
    """``MAX + 1`` for a recording with no skill yet — the scope of
    ``idx_skill_recordings_draft_source_version`` (same rule as
    ``routes_device_recordings._next_provisional_version``)."""
    row = store._fetchone(
        connection,
        "SELECT COALESCE(MAX(version), 0) AS mv FROM skill_recordings "
        "WHERE tenant_id = %s AND team_session_id = %s AND source_key = %s AND skill_id IS NULL",
        (tenant_id, team_session_id, source_key))
    return int(dict(row or {}).get("mv") or 0) + 1


def _keep_stored_effect(current: dict, prepared: dict) -> dict:
    """TD-0932: ``prepared`` with the edited row's stored ``effect`` when no kept step
    carries an explicit per-step mark. A kept ``read`` has no commit point (as
    ``prepare_step_list`` reports for a derived ``read``); a ``write`` that no longer has
    one stays unclassified (NULL ⇒ write, fail-closed) rather than a write with nothing
    to pause before."""
    from ..devices import step_recordings

    stored = current.get("effect")
    marked = any(isinstance(s, dict) and s.get("effect") is not None
                 for s in prepared.get("steps") or [])
    if marked or stored not in step_recordings.EFFECTS or (
            stored == "write" and prepared.get("submit_seq") is None):
        return prepared
    return {**prepared, "effect": stored,
            "submit_seq": None if stored == "read" else prepared.get("submit_seq")}


def save_step_list(store, *, current: dict, prepared: dict, actor: str) -> dict:
    """Save an edited step list as a NEW version (spec teach-recorded-workflow-e2e R-3 /
    D-4) — for a skill's recording and for a provisional teach recording alike.

    ``current`` is the edited row (tenant-scoped by the caller), ``prepared`` the output
    of ``devices.step_recordings.prepare_step_list`` (validated steps, remapped param
    schema, recomputed sign-in boundary). The edited row is snapshotted and left as is
    (a run or a test replay pinned to it keeps its evidence; a newer version makes that
    evidence stale), the new row is a ``draft`` whose ``parent_recording_id`` is the edited
    one, the teach steps bound to the old id follow the new one, and a skill's dependents
    are offered the new version (nothing auto-migrates). A changed step — e.g. one marked
    ``write`` — changes ``recorded_steps``, hence ``write_approvals.workflow_fingerprint``
    of any workflow that adopts it: its standing approvals stop matching (MCP R-13).
    The new row's ``effect`` column (TD-0674, what ``edge_dispatch`` pauses on) is the
    steps' class (``step_recordings.derive_effect``) when ANY kept step carries its own
    ``effect`` mark; when none does, the edited row's stored class is kept (TD-0932:
    deleting a noise step is not a reclassification — it must not tighten ``read`` to
    write, nor loosen anything). Nothing stored and nothing marked ⇒ NULL, i.e. write
    (fail-closed, as ``copy_on_write``)."""
    from ..devices import step_recordings

    prepared = _keep_stored_effect(current, prepared)
    tenant_id, old_id = current["tenant_id"], current["id"]
    skill_id = current.get("skill_id")
    snapshot_version(store, recording_id=old_id, tenant_id=tenant_id, actor=actor)
    new_id = f"rec_{uuid4().hex[:12]}"
    with store._conn() as c:
        version = (next_version(store, skill_id=skill_id, tenant_id=tenant_id) if skill_id
                   else next_provisional_version(
                       store, c, tenant_id=tenant_id,
                       team_session_id=current.get("team_session_id"),
                       source_key=current.get("source_key")))
        store._exec(
            c,
            "INSERT INTO skill_recordings (id, skill_id, tenant_id, name, version, "
            "current_version, recorded_steps, recorded_by, created_by, status, "
            "parent_recording_id, session_phase_end, session_ref, team_session_id, "
            "source_key, target_url, dynamic_param_config, effect) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'draft',%s,%s,%s,%s,%s,%s,%s,%s)",
            (new_id, skill_id, tenant_id, current.get("name") or "", version, version,
             store._json(prepared["steps"]), actor, actor, old_id,
             prepared["session_phase_end"], current.get("session_ref"),
             current.get("team_session_id"), current.get("source_key"),
             current.get("target_url"), store._json(prepared["config"] or []),
             prepared["effect"]))
        rebound = step_recordings.rebind_recording(
            store, c, tenant_id=tenant_id, from_recording_id=old_id, to_recording_id=new_id)
    store.audit(event_type="recording.steps.saved", actor=actor, tenant_id=tenant_id,
                payload={"recording_id": new_id, "parent_recording_id": old_id,
                         "skill_id": skill_id, "version": version,
                         "step_count": len(prepared["steps"]),
                         "submit_seq": prepared["submit_seq"], "effect": prepared["effect"],
                         "teach_steps_rebound": rebound})
    proposals = propose_recording_upgrade(
        store, tenant_id=tenant_id, skill_id=skill_id, recording_id=new_id,
        from_version=current.get("version"), to_version=version, actor=actor)
    return {"recording_id": new_id, "parent_recording_id": old_id, "version": version,
            "status": "draft", "submit_seq": prepared["submit_seq"],
            "effect": prepared["effect"], "teach_steps_rebound": rebound,
            "upgrade_proposals": proposals}


__all__ = [
    "IMMUTABLE_STATUSES",
    "PROMOTABLE_STATUSES",
    "copy_on_write",
    "next_provisional_version",
    "next_version",
    "promote_tested",
    "propose_recording_upgrade",
    "save_step_list",
    "snapshot_version",
]
