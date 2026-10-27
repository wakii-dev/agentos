"""Store-backed session→worker binding resolution for a workflow run.

Harness components: **Context** (which stored login belongs to which fetch
worker) and **Security** (tenant scoping plus revoked filtering on every lookup).
Everything here touches PostgreSQL through the injected ``store`` handle with
parameterized statements only; the pure definition scanning it builds on lives in
``session_requirements``.

Resolution order per worker is unchanged: recording ``session_ref`` first
(per-workflow by construction), then the workflow-scoped binding snapshot, then
the legacy global ``session_worker_binding`` row. Fail-closed: a worker with no
eligible, tenant-matched, non-revoked session is simply absent from the map, so
the run still fails loudly at fetch time.

Extracted verbatim from ``session_preflight`` (MR !394 Stage 10, package 2A.1) to
keep every source file inside the 500-LOC budget; ``session_preflight`` re-exports
every public name, so no caller import changed.
"""

from __future__ import annotations

import logging
from typing import Any

from .session_requirements import (
    browser_recording_worker_ids,
    definition_fetch_capabilities,
)

logger = logging.getLogger(__name__)


def collect_recording_session_keys(definition: Any, store: Any,
                                   tenant_id: str | None = None) -> set[str]:
    """Resolve portal sessions bound to RECORDING-replay fetch steps.

    A browser-recording fetch step binds its portal session on the RECORDING
    (``skill_recordings.session_ref``), NOT via a ``*_session_key`` field in the
    workflow definition — so :func:`collect_session_keys` (field-name based) misses
    it. Scan the def for referenced ``recording_id``s and resolve each recording's
    ``session_ref`` (tenant-scoped) so the run-start liveness probe covers the
    recording-replay session too (this is exactly the session whose portal-death made
    a replay die on 'Selector not found' at a login page). Best-effort: a resolution
    error yields an empty set (that session simply isn't probed — no worse than
    before).

    Only session_refs that actually RESOLVE TO A SESSION ROW are returned, using the
    same ``JOIN sessions`` + non-revoked filter as
    :func:`_resolve_session_from_recording` — the function that decides which session
    the replay will really read. Without the join the two disagreed: a DANGLING
    ``session_ref`` (the v2→v3 ETL imports recordings but not the teach-time session
    rows — ``rec_1b9e46d1e6ed`` → ``sess_3a647b3bf453``, which has no ``sessions``
    row) was still handed to the liveness gate, which reported it ``unknown /
    UNPROBEABLE`` and refused the run with 409 ``SESSION_NOT_READY`` +
    ``recommended_action: "configure"``. That is a dead end no user action can clear,
    on a process the binder would have served from its live binding — observed on
    every recording-replay workflow of the agentos cluster (O-5 E2E,
    docs/_handoff/v3-e2e-api-done.md). A ref with no session row carries NO liveness
    information; if the worker genuinely has no usable session the fetch step still
    fails loud at run time (``SessionNotBoundError``) or parks as ``awaiting_login``,
    which is the resolvable outcome.
    """
    rec_ids: set[str] = set()

    def scan(node: Any) -> None:
        if isinstance(node, dict):
            rid = node.get("recording_id")
            if isinstance(rid, str) and rid:
                rec_ids.add(rid)
            for v in node.values():
                scan(v)
        elif isinstance(node, list):
            for x in node:
                scan(x)

    scan(definition)
    if not rec_ids:
        return set()
    try:
        with store._conn() as c:
            if tenant_id is not None:
                rows = store._fetchall(
                    c, "SELECT ar.session_ref FROM skill_recordings ar "
                       "JOIN sessions s ON s.key = ar.session_ref "
                       "WHERE ar.id = ANY(%s) AND ar.tenant_id=%s "
                       "AND COALESCE(s.revoked, FALSE) = FALSE",
                    (list(rec_ids), tenant_id))
            else:
                rows = store._fetchall(
                    c, "SELECT ar.session_ref FROM skill_recordings ar "
                       "JOIN sessions s ON s.key = ar.session_ref "
                       "WHERE ar.id = ANY(%s) "
                       "AND COALESCE(s.revoked, FALSE) = FALSE",
                    (list(rec_ids),))
        out = set()
        for r in rows:
            sref = (store._row(r) or {}).get("session_ref")
            if sref:
                out.add(sref)
        return out
    except Exception as exc:  # noqa: BLE001 - best-effort; unresolved → simply not probed
        logger.warning("recording session-key resolution failed: %s", exc)
        return set()


def _recording_ids_by_worker(definition: Any) -> dict[str, str]:
    """Extract ``{worker_id: recording_id}`` from the definition's steps.

    Each step's ``config.skill_spec.operations[].params.recording_id`` is the
    recording_id baked into THIS workflow at activation time — per-workflow by nature.
    Only includes non-pending (real taught) recording ids.
    """
    out: dict[str, str] = {}
    steps = definition.get("steps") if isinstance(definition, dict) else None
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        spec = (
            (step.get("config") or {}).get("skill_spec")
            if isinstance(step.get("config"), dict)
            else None
        )
        if not isinstance(spec, dict):
            continue
        aid = spec.get("skill_id")
        if not aid:
            continue
        for op in spec.get("operations") or []:
            p = op.get("params") or {} if isinstance(op, dict) else {}
            if op.get("kind") == "fetch" and p.get("source") == "recording":
                rid = p.get("recording_id")
                # Skip pending sentinels (rec_pending_*) — they have no session_ref.
                if rid and not rid.startswith("rec_pending"):
                    out[str(aid)] = str(rid)
                    break  # first real recording per worker is enough
    return out


def _resolve_session_from_recording(
    store, conn, recording_id: str, tenant_id: str
) -> str | None:
    """Resolve the session_key from a recording's session_ref (skill_recordings table).

    This is the RECORDING-FIRST resolution path: each recording captures the login
    session used during teach, stored as ``session_ref``. Since recording_id is
    per-workflow (baked into definition_json), this lookup is inherently workflow-scoped
    without needing an extra binding table.

    Returns the session_key if the recording has a live (non-revoked) session_ref,
    None otherwise.
    """
    if not recording_id:
        return None
    row = store._fetchone(
        conn,
        "SELECT ar.session_ref FROM skill_recordings ar "
        "JOIN sessions s ON s.key = ar.session_ref "
        "WHERE ar.id = ? AND ar.tenant_id = ? "
        "AND ar.session_ref IS NOT NULL "
        "AND COALESCE(s.revoked, FALSE) = FALSE "
        "LIMIT 1",
        (recording_id, tenant_id),
    )
    if row and row.get("session_ref"):
        return row["session_ref"]
    return None


def _fetch_worker_ids(definition: Any) -> set[str]:
    """The fetch WORKER ids a definition needs at run time, from BOTH channels the
    manual path binds (``routes_runs._bind_run_sessions``):

      * capability-based per-portal fetch workers — each ``fetch.cqt/bi/einvoice``
        capability the definition declares, resolved to its worker via the registry
        (``find_by_capability``); and
      * browser-recording fetch workers — ``browser_recording_worker_ids`` (their login
        session is bound at CAPTURE, so they carry no capability in the wizard).

    Returns the union. The worker registry is lazily bootstrapped (the scheduled-run
    activity runs in a worker that may not have registered the finance roster yet)."""
    from .workers.registry import worker_registry
    from .workers.bootstrap_finance import register_finance_workers

    if not worker_registry.list_all():
        register_finance_workers(worker_registry)

    worker_ids: set[str] = set(browser_recording_worker_ids(definition))
    for capability in definition_fetch_capabilities(definition):
        for spec in worker_registry.find_by_capability(capability):
            worker_ids.add(str(spec.worker_id))
    return worker_ids


def service_session_bindings(
    store, definition: Any, tenant_id: str, *, workflow_id: str | None = None
) -> dict[str, str]:
    """``{session_key: worker_id}`` for the definition's fetch workers resolved from a
    TENANT-LEVEL SERVICE SESSION (board F-1) — for a SCHEDULED/Autopilot run that has
    NO human at run-start to bind a login session.

    A service session is a ``session_worker_binding`` row whose human owner explicitly
    delegated it for UNATTENDED reuse (``service_eligible = TRUE``, set via the
    /sessions/{key}/service-authorize endpoint). This selects ONLY such rows that are
    tenant-matched (the session's ``tenant_id`` == this run's ``chain``), non-revoked,
    and whose ``worker_id`` is a fetch worker THIS definition needs.

    D4 recording-first resolution: since recording_id is per-workflow (baked into
    definition_json at activation), we resolve session from recording→session_ref
    FIRST — this is inherently workflow-scoped without needing an extra binding table.
    Falls back to workflow_session_bindings (snapshot), then legacy global
    session_worker_binding.

    The result is injected into the scheduled run's ``_session_worker_map`` so the SAME
    ``_read_session_state`` path resolves it at fetch time — REUSING the existing seam
    (no read-path change). Fail-closed + tenant-scoped: a fetch step with no eligible,
    tenant-matched, non-revoked service session is simply absent from the map, so the
    run still fails LOUD at fetch time ("no bound login session") — that surfaces the
    missing pre-authorization, it is NOT a silent pass.

    Mirrors ``browser_recording_bindings`` (store-backed JOIN + tenant/revoked filter);
    most-recent binding wins per worker so a re-authorized session supersedes an old one."""
    out: dict[str, str] = {}
    worker_ids = _fetch_worker_ids(definition)
    if not worker_ids:
        return out

    # Pre-compute {worker_id → recording_id} from the definition for recording-first lookup.
    rec_map = _recording_ids_by_worker(definition)

    with store._conn() as c:
        for worker_id in sorted(worker_ids):
            # Priority 1: recording → session_ref (per-workflow, no cross-workflow leak).
            recording_id = rec_map.get(worker_id)
            if recording_id:
                session_key = _resolve_session_from_recording(
                    store, c, recording_id, tenant_id
                )
                if session_key:
                    out[session_key] = worker_id
                    logger.debug(
                        "D4-recording-first: service worker=%s resolved session=%s via "
                        "recording=%s session_ref",
                        worker_id, session_key, recording_id,
                    )
                    continue

            # Priority 2: workflow-scoped binding (snapshot from activate).
            if workflow_id:
                try:
                    from services.runtime.workflow_session_bindings import resolve_scoped_session

                    scoped_key = resolve_scoped_session(
                        store,
                        workflow_id=workflow_id,
                        worker_id=worker_id,
                        tenant_id=tenant_id,
                    )
                    if scoped_key:
                        out[scoped_key] = worker_id
                        logger.debug(
                            "D4-scoped: service worker=%s resolved session=%s via "
                            "workflow_session_bindings (workflow=%s)",
                            worker_id, scoped_key, workflow_id,
                        )
                        continue
                except Exception:
                    pass  # fall through to legacy

            # Priority 3: legacy global lookup (fallback) — service_eligible only.
            row = store._fetchone(
                c,
                "SELECT b.session_key FROM session_worker_binding b "
                "JOIN sessions s ON s.key = b.session_key "
                "WHERE b.worker_id = ? AND b.service_eligible = TRUE "
                "AND s.tenant_id = ? AND COALESCE(s.revoked, FALSE) = FALSE "
                "ORDER BY b.bound_at DESC LIMIT 1",
                (worker_id, tenant_id),
            )
            if row and row["session_key"]:
                out[row["session_key"]] = worker_id
                if workflow_id:
                    logger.info(
                        "D4-fallback: service_session for worker=%s resolved via legacy "
                        "session_worker_binding (workflow=%s — no recording session_ref, "
                        "no scoped binding)",
                        worker_id, workflow_id,
                    )
    return out


def browser_recording_bindings(
    store, definition: Any, tenant_id: str, *, workflow_id: str | None = None
) -> dict[str, str]:
    """``{session_key: worker_id}`` for the definition's browser-recording fetch workers
    whose login session is already bound (at capture) — to thread into the run's
    ``_session_worker_map`` so a replay can read its session. Tenant-scoped + skips
    revoked sessions. Empty when no such worker has a live bound session (the run then
    surfaces the fail-closed 'no bound login session' so a missing teach is visible).

    D4 recording-first resolution: since recording_id is per-workflow (baked into
    definition_json at activation), we resolve session from recording→session_ref
    FIRST — this is inherently workflow-scoped without needing an extra binding table.
    Falls back to workflow_session_bindings (snapshot), then legacy global
    session_worker_binding."""
    out: dict[str, str] = {}
    worker_ids = browser_recording_worker_ids(definition)
    if not worker_ids:
        return out

    # Pre-compute {worker_id → recording_id} from the definition for recording-first lookup.
    rec_map = _recording_ids_by_worker(definition)

    with store._conn() as c:
        for worker_id in sorted(worker_ids):
            # Priority 1: recording → session_ref (per-workflow, no cross-workflow leak).
            recording_id = rec_map.get(worker_id)
            if recording_id:
                session_key = _resolve_session_from_recording(
                    store, c, recording_id, tenant_id
                )
                if session_key:
                    out[session_key] = worker_id
                    logger.debug(
                        "D4-recording-first: worker=%s resolved session=%s via "
                        "recording=%s session_ref",
                        worker_id, session_key, recording_id,
                    )
                    continue

            # Priority 2: workflow-scoped binding (snapshot from activate).
            if workflow_id:
                try:
                    from services.runtime.workflow_session_bindings import resolve_scoped_session

                    scoped_key = resolve_scoped_session(
                        store,
                        workflow_id=workflow_id,
                        worker_id=worker_id,
                        tenant_id=tenant_id,
                    )
                    if scoped_key:
                        out[scoped_key] = worker_id
                        logger.debug(
                            "D4-scoped: worker=%s resolved session=%s via "
                            "workflow_session_bindings (workflow=%s)",
                            worker_id, scoped_key, workflow_id,
                        )
                        continue
                except Exception:
                    pass  # fall through to legacy

            # Priority 3: legacy global lookup (fallback) — login sessions only.
            from .session_vault import MACHINE_KEY_PREFIXES, PERSONAL_SESSION_KEY_SQL
            row = store._fetchone(
                c,
                "SELECT b.session_key FROM session_worker_binding b "
                "JOIN sessions s ON s.key = b.session_key "
                "WHERE b.worker_id = ? AND s.tenant_id = ? "
                "AND COALESCE(s.revoked, FALSE) = FALSE "
                f"AND {PERSONAL_SESSION_KEY_SQL} "
                "ORDER BY b.bound_at DESC LIMIT 1",
                (worker_id, tenant_id, MACHINE_KEY_PREFIXES),
            )
            if row and row["session_key"]:
                out[row["session_key"]] = worker_id
                logger.info(
                    "D4-fallback: browser_recording session for worker=%s resolved via "
                    "legacy session_worker_binding (workflow=%s — no recording session_ref, "
                    "no scoped binding)",
                    worker_id, workflow_id,
                )
    return out
