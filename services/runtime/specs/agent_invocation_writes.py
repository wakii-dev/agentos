"""``agent_invocations`` start/finish writes for an ``ai_generated`` step (TD-0154).

Extracted from ``run_agent_spec_exec`` (which was already over the 500-LOC code-health
ceiling) so the invocation-persistence concern lives in one bounded module and the
shared executor/activity path stays inside budget. ``run_agent_spec_exec`` re-imports
``_record_invocation_start`` / ``_record_invocation_finish`` from here, so every existing
caller and the Agent Work diagram keep the identical write contract.

TD-0154 — decouple the workflow STEP identity from the REGISTRY identity
------------------------------------------------------------------------
``agent_invocations`` conflated two things:

  * ``task_id``  — the workflow STEP id (a graph node). ALWAYS present.
  * ``agent_id`` — a REGISTRY reference (FK → ``agents.agent_id`` ON DELETE RESTRICT).

A dynamic-team node (``file_giao_dich`` / ``transform_*`` / ``report_output``) is NOT a
row in ``agents``. Binding the raw step id to ``agent_id`` therefore failed the FK, and
the write was swallowed to a WARNING — so a SUCCESSFUL dynamic run recorded ZERO
``agent_invocations`` (UI/output green, but AgentOps audit/telemetry EMPTY — a Harness
AgentOps violation). PG-only: the SQLite double never enforced the FK, masking it.

Fix at the GENERIC boundary (not per-case): ``agent_id`` binds ONLY a real registry
agent, else ``NULL`` (the column is made nullable by the
``agent_invocations_agent_id_nullable`` migration). The invocation ALWAYS records,
identified by ``task_id`` + ``display_name_at_decision`` — so audit/telemetry is
complete for dynamic teams and the run-page diagram overlays them by ``task_id``.
Fail-loud, never silent-wrong: an unexpected FK rejection (registry row deleted between
the check and the write) takes a DURABLE-AUDIT fallback (record decoupled with
``agent_id=NULL``); any OTHER write error PROPAGATES instead of the old
swallow-to-warning.
"""
from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

from psycopg.errors import IntegrityError

logger = logging.getLogger("agentops.specs.run_agent_spec_exec")


def _output_hash(outputs: dict[str, Any]) -> str:
    if not outputs:
        return ""
    try:
        return hashlib.sha256(
            json.dumps(outputs, sort_keys=True, default=str).encode()
        ).hexdigest()[:16]
    except Exception:  # noqa: BLE001 - hashing is metadata only, never fatal
        return ""


def _serialize_output_json(outputs: dict[str, Any] | None) -> str | None:
    """Serialize an interpreter output dict to a JSON string for the
    ``agent_invocations.output_json`` column (MR-D / P0-5). Returns ``None`` for
    an empty/None output so a NULL persists (the cache path treats NULL as "no
    re-readable output" → re-run, never an empty sentinel). Never raises — the
    interpreter result is the authoritative outcome; this is the cache/diagram
    side-channel."""
    if not outputs:
        return None
    try:
        return json.dumps(outputs, default=str)
    except (TypeError, ValueError):  # pragma: no cover - default=str covers most
        return None


def _is_registered_agent(store: Any, agent_id: str) -> bool:
    """``True`` iff ``agent_id`` is a row in ``agents`` (a real registry identity).

    TD-0154: a dynamic-team node's persona is frequently NOT registered — its
    identity is the workflow step (``task_id``), not a registry agent. The
    ``agent_invocations.agent_id`` FK (→ agents, RESTRICT) only tolerates a
    registered id or NULL, so this decides whether to BIND the FK or record the
    invocation DECOUPLED (``agent_id=NULL``)."""
    if not agent_id:
        return False
    with store._conn() as c:
        return store._fetchone(
            c, "SELECT 1 FROM agents WHERE agent_id=?", (agent_id,)
        ) is not None


def _insert_invocation_start_row(
    store: Any, *, invocation_id: str, agent_id: str | None, run_id: str,
    step_id: str, attempt: int, display_name: str, tenant_id: str | None,
) -> None:
    """The raw ``running`` upsert — ONE place, so the primary write and the
    durable-audit fallback bind identical columns (idempotent on ``invocation_id``)."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO agent_invocations "
            "(invocation_id, agent_id, run_id, task_id, attempt, status, "
            "display_name_at_decision, started_at, tenant_id) "
            "VALUES (?, ?, ?, ?, ?, 'running', ?, ?, ?) "
            "ON CONFLICT (invocation_id) DO UPDATE SET status='running', started_at=?",
            (invocation_id, agent_id, run_id, step_id, attempt, display_name,
             store._now(), tenant_id, store._now()),
        )


def _record_invocation_start(
    store: Any, *, invocation_id: str, agent_id: str, run_id: str, step_id: str,
    attempt: int, display_name: str, tenant_id: str | None,
) -> None:
    """Upsert a ``running`` ``agent_invocations`` row (idempotent on retry).

    Mirrors ``AgentRuntime._record_invocation_start`` so the Agent Work diagram
    overlays this node identically to a registered-activity agent.

    TD-0154 — decouple the STEP identity (``task_id``, always present) from the
    REGISTRY identity (``agent_id``, an optional FK → ``agents``): a dynamic-team
    node's persona is usually NOT a registry row, so binding the raw step id to
    ``agent_id`` failed the FK (RESTRICT) and the invocation (AgentOps
    audit/telemetry) was SILENTLY dropped to a WARNING — a successful run recorded
    ZERO invocations. Now ``agent_id`` binds ONLY a real registry agent, else NULL —
    the invocation ALWAYS records (identity via ``task_id`` +
    ``display_name_at_decision``), so audit/telemetry stays complete for dynamic
    teams (Harness AgentOps invariant).

    Fail-loud, never silent-wrong: an unexpected FK rejection (e.g. the registry row
    was deleted between the check and the write) takes a DURABLE-AUDIT fallback
    (record decoupled, ``agent_id=NULL``) rather than dropping the row; any OTHER
    write fault PROPAGATES (the caller surfaces it) instead of the old
    swallow-to-warning that hid the whole observability loss."""
    registry_agent_id = agent_id if _is_registered_agent(store, agent_id) else None
    try:
        _insert_invocation_start_row(
            store, invocation_id=invocation_id, agent_id=registry_agent_id,
            run_id=run_id, step_id=step_id, attempt=attempt,
            display_name=display_name, tenant_id=tenant_id,
        )
    except IntegrityError as exc:
        # Only an agent_id FK race should reach here (the registry row vanished
        # between the check and the write). Re-record DECOUPLED (agent_id=NULL) so
        # the audit row is NEVER lost — this is the durable-audit fallback. If we
        # were ALREADY writing NULL, the fault is NOT the agent_id FK (e.g. a run_id
        # FK / other integrity error) → re-raise (fail-loud, never silent-wrong).
        if registry_agent_id is None:
            raise
        logger.warning(
            "agent_invocations agent_id FK fallback → decoupled NULL "
            "(run=%s step=%s agent=%s): %s", run_id, step_id, agent_id, exc)
        _insert_invocation_start_row(
            store, invocation_id=invocation_id, agent_id=None, run_id=run_id,
            step_id=step_id, attempt=attempt, display_name=display_name,
            tenant_id=tenant_id,
        )


def _record_invocation_finish(
    store: Any, *, invocation_id: str, status: str,
    outputs: dict[str, Any] | None = None, error: str | None = None,
) -> None:
    """Finish the ``agent_invocations`` row (mirrors AgentRuntime). Best-effort.

    MR-D / P0-5: persists the REAL output to ``output_json`` (JSON TEXT) so a
    later at-least-once retry (same invocation_id) returns the actual prior
    output from the cache instead of a ``{_cached:True}`` sentinel that drops the
    fetch/agent result. The row is keyed by ``invocation_id`` (no ``agent_id`` FK
    is touched), so this stays best-effort — a stale ``running`` row is a display
    concern, not an audit-loss (the start-write already recorded the invocation)."""
    try:
        with store._conn() as c:
            store._exec(
                c,
                "UPDATE agent_invocations SET status=?, output_hash=?, output_json=?, "
                "finished_at=?, error_code=? WHERE invocation_id=?",
                (status, _output_hash(outputs or {}), _serialize_output_json(outputs),
                 store._now(), error, invocation_id),
            )
    except Exception as exc:  # noqa: BLE001 - status update is a display side-channel
        logger.warning(
            "agent_invocations finish write failed (inv=%s): %s", invocation_id, exc)


__all__ = [
    "_record_invocation_start",
    "_record_invocation_finish",
    "_serialize_output_json",
    "_output_hash",
    "_is_registered_agent",
    "_insert_invocation_start_row",
]
