"""``worker_invocations`` start/finish writes for an ``ai_generated`` step (TD-0154).

Extracted from ``run_skill_spec_exec`` (which was already over the 500-LOC code-health
ceiling) so the invocation-persistence concern lives in one bounded module and the
shared executor/activity path stays inside budget. ``run_skill_spec_exec`` re-imports
``_record_invocation_start`` / ``_record_invocation_finish`` from here, so every existing
caller and the Worker Work diagram keep the identical write contract.

TD-0154 — decouple the workflow STEP identity from the REGISTRY identity
------------------------------------------------------------------------
``worker_invocations`` conflated two things:

  * ``task_id``  — the workflow STEP id (a graph node). ALWAYS present.
  * ``worker_id`` — a REGISTRY reference (FK → ``workers.worker_id`` ON DELETE RESTRICT).

A dynamic-team node (``file_giao_dich`` / ``transform_*`` / ``report_output``) is NOT a
row in ``workers``. Binding the raw step id to ``worker_id`` therefore failed the FK, and
the write was swallowed to a WARNING — so a SUCCESSFUL dynamic run recorded ZERO
``worker_invocations`` (UI/output green, but AgentOS audit/telemetry EMPTY — a Harness
AgentOS violation). PG-only: the SQLite double never enforced the FK, masking it.

Fix at the GENERIC boundary (not per-case): ``worker_id`` binds ONLY a real registry
worker, else ``NULL`` (the column is made nullable by the
``worker_invocations_worker_id_nullable`` migration). The invocation ALWAYS records,
identified by ``task_id`` + ``display_name_at_decision`` — so audit/telemetry is
complete for dynamic teams and the run-page diagram overlays them by ``task_id``.
Fail-loud, never silent-wrong: an unexpected FK rejection (registry row deleted between
the check and the write) takes a DURABLE-AUDIT fallback (record decoupled with
``worker_id=NULL``); any OTHER write error PROPAGATES instead of the old
swallow-to-warning.
"""
from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

from psycopg.errors import IntegrityError

logger = logging.getLogger("agentos.specs.run_skill_spec_exec")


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
    ``worker_invocations.output_json`` column (MR-D / P0-5). Returns ``None`` for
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


#: The seeded stand-in for "this invocation has no registry worker".
#: v2 made ``worker_invocations.worker_id`` NULLable for exactly this case (TD-0154);
#: v3 keeps the column ``NOT NULL`` + FK → ``workers`` (SDD 2.3 / ADR-0058: every skill
#: call belongs to a worker ON THE ROSTER) and the T-33 handoff §5.3 prescribes binding
#: the already-seeded sentinel instead of widening the schema. The node identity is NOT
#: lost — it stays in ``task_id`` + ``display_name_at_decision`` (and ``skill_id`` where
#: the caller has it), which is what the run diagram overlays by.
#: TD-0373/TD-0473: the sentinel is the DEDICATED ``__unattributed__`` worker, seeded by
#: ``migrations/unattributed_worker.py`` (it used to be ``__governance__``, which blurred
#: real governance gates with owner-less nodes in per-worker telemetry).
from services.runtime.migrations.unattributed_worker import (  # noqa: E402
    UNATTRIBUTED_WORKER_ID as _UNATTRIBUTED_WORKER_ID,
)


def _is_registered_worker(store: Any, worker_id: str) -> bool:
    """``True`` iff ``worker_id`` is a row in ``workers`` (a real registry identity).

    TD-0154: a dynamic-team node's persona is frequently NOT registered — its
    identity is the workflow step (``task_id``), not a registry worker. The
    ``worker_invocations.worker_id`` FK (→ workers, RESTRICT) only tolerates a
    registered id or NULL, so this decides whether to BIND the FK or record the
    invocation DECOUPLED (``worker_id=NULL``)."""
    if not worker_id:
        return False
    with store._conn() as c:
        return store._fetchone(
            c, "SELECT 1 FROM workers WHERE worker_id=?", (worker_id,)
        ) is not None


def _insert_invocation_start_row(
    store: Any, *, invocation_id: str, worker_id: str | None, run_id: str,
    step_id: str, attempt: int, display_name: str, tenant_id: str | None,
) -> None:
    """The raw ``running`` upsert — ONE place, so the primary write and the
    durable-audit fallback bind identical columns (idempotent on ``invocation_id``)."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO worker_invocations "
            "(invocation_id, worker_id, run_id, task_id, attempt, status, "
            "display_name_at_decision, started_at, tenant_id) "
            "VALUES (?, ?, ?, ?, ?, 'running', ?, ?, ?) "
            "ON CONFLICT (invocation_id) DO UPDATE SET status='running', started_at=?",
            # ``tenant_id`` is NOT NULL DEFAULT '' — an explicit NULL violates it, so
            # an untagged write binds '' (the repo-wide "no tenant" marker).
            (invocation_id, worker_id, run_id, step_id, attempt, display_name,
             store._now(), tenant_id or "", store._now()),
        )


def _record_invocation_start(
    store: Any, *, invocation_id: str, worker_id: str, run_id: str, step_id: str,
    attempt: int, display_name: str, tenant_id: str | None,
) -> None:
    """Upsert a ``running`` ``worker_invocations`` row (idempotent on retry).

    Mirrors ``WorkerRuntime._record_invocation_start`` so the Worker Work diagram
    overlays this node identically to a registered-activity worker.

    TD-0154 — decouple the STEP identity (``task_id``, always present) from the
    REGISTRY identity (``worker_id``, an optional FK → ``workers``): a dynamic-team
    node's persona is usually NOT a registry row, so binding the raw step id to
    ``worker_id`` failed the FK (RESTRICT) and the invocation (AgentOS
    audit/telemetry) was SILENTLY dropped to a WARNING — a successful run recorded
    ZERO invocations. Now ``worker_id`` binds ONLY a real registry worker, else NULL —
    the invocation ALWAYS records (identity via ``task_id`` +
    ``display_name_at_decision``), so audit/telemetry stays complete for dynamic
    teams (Harness AgentOS invariant).

    v3 change: the column is ``NOT NULL`` + FK (TD-0154's nullability was NOT ported —
    SDD 2.3), so an unregistered node binds the seeded ``_UNATTRIBUTED_WORKER_ID``
    sentinel rather than NULL. The invocation STILL always records; the node identity
    stays in ``task_id`` + ``display_name_at_decision``.

    Fail-loud, never silent-wrong: an unexpected FK rejection (e.g. the registry row
    was deleted between the check and the write) takes a DURABLE-AUDIT fallback
    (re-record under the sentinel) rather than dropping the row; any OTHER write fault
    PROPAGATES (the caller surfaces it) instead of the old swallow-to-warning that hid
    the whole observability loss."""
    registry_worker_id = (
        worker_id if _is_registered_worker(store, worker_id) else _UNATTRIBUTED_WORKER_ID
    )
    try:
        _insert_invocation_start_row(
            store, invocation_id=invocation_id, worker_id=registry_worker_id,
            run_id=run_id, step_id=step_id, attempt=attempt,
            display_name=display_name, tenant_id=tenant_id,
        )
    except IntegrityError as exc:
        # Only a worker_id FK race should reach here (the registry row vanished
        # between the check and the write). Re-record DECOUPLED (worker_id=NULL) so
        # the audit row is NEVER lost — this is the durable-audit fallback. If we
        # were ALREADY writing NULL, the fault is NOT the worker_id FK (e.g. a run_id
        # FK / other integrity error) → re-raise (fail-loud, never silent-wrong).
        if registry_worker_id == _UNATTRIBUTED_WORKER_ID:
            raise
        logger.warning(
            "worker_invocations worker_id FK fallback → sentinel %r "
            "(run=%s step=%s worker=%s): %s",
            _UNATTRIBUTED_WORKER_ID, run_id, step_id, worker_id, exc)
        _insert_invocation_start_row(
            store, invocation_id=invocation_id, worker_id=_UNATTRIBUTED_WORKER_ID,
            run_id=run_id, step_id=step_id, attempt=attempt,
            display_name=display_name, tenant_id=tenant_id,
        )


def _record_invocation_finish(
    store: Any, *, invocation_id: str, status: str,
    outputs: dict[str, Any] | None = None, error: str | None = None,
) -> None:
    """Finish the ``worker_invocations`` row (mirrors WorkerRuntime). Best-effort.

    MR-D / P0-5: persists the REAL output to ``output_json`` (JSON TEXT) so a
    later at-least-once retry (same invocation_id) returns the actual prior
    output from the cache instead of a ``{_cached:True}`` sentinel that drops the
    fetch/worker result. The row is keyed by ``invocation_id`` (no ``worker_id`` FK
    is touched), so this stays best-effort — a stale ``running`` row is a display
    concern, not an audit-loss (the start-write already recorded the invocation)."""
    try:
        with store._conn() as c:
            store._exec(
                c,
                "UPDATE worker_invocations SET status=?, output_hash=?, output_json=?, "
                "finished_at=?, error_code=? WHERE invocation_id=?",
                (status, _output_hash(outputs or {}), _serialize_output_json(outputs),
                 store._now(), error, invocation_id),
            )
    except Exception as exc:  # noqa: BLE001 - status update is a display side-channel
        logger.warning(
            "worker_invocations finish write failed (inv=%s): %s", invocation_id, exc)


__all__ = [
    "_UNATTRIBUTED_WORKER_ID",
    "_record_invocation_start",
    "_record_invocation_finish",
    "_serialize_output_json",
    "_output_hash",
    "_is_registered_worker",
    "_insert_invocation_start_row",
]
