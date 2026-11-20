"""Store-backed session→worker binding resolution for a workflow run.

Harness components: **Context** (which stored login belongs to which fetch
worker) and **Security** (tenant scoping plus revoked filtering on every lookup).
Everything here touches PostgreSQL through the injected ``store`` handle with
parameterized statements only; the pure definition scanning it builds on lives in
``session_requirements``.

Resolution order: recording ``session_ref`` first, per recording USAGE (spec
recording-screenshot-evidence R-11 — keyed by the recording, so two usages of one
library skill never share a session), then, per worker, the workflow-scoped binding
snapshot, then the legacy global ``session_worker_binding`` row. Fail-closed: a worker with no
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
    PORTAL_API_CAPABILITY,
    browser_recording_worker_ids,
    definition_fetch_capabilities,
    portal_session_needs_for_inputs,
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
    same ``JOIN sessions`` + non-revoked filter as ``recording_authority.recording_rows``
    (:func:`_recording_first_bindings`) — the lookup that decides which session the
    replay will really read. Without the join the two disagreed: a DANGLING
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


def _recording_first_bindings(store, conn, definition: Any, tenant_id: str,
                              worker_ids: set[str]) -> tuple[dict[str, str], set[str]]:
    """Priority 1, per recording USAGE (spec recording-screenshot-evidence R-11).

    Returns ``{session_ref: login identity}`` for every step × recording the definition
    names whose recording (tenant-scoped) has a live ``session_ref`` — the identity is the
    recording's owner (``recording_authority.grant_for``), so two usages of one library
    skill on two portals land as two entries — plus the worker ids that still need the
    worker-keyed fallbacks: a worker naming no taught recording, or a SELF-owned recording
    with no live session (unchanged legacy behaviour). A cross-skill (library) usage
    never falls back: a worker-keyed pick cannot tell its usages' portals apart."""
    from .recording_authority import grant_for, recording_rows, recording_usages

    usages = [(sid, rid) for sid, rid in recording_usages(definition) if sid in worker_ids]
    rows = recording_rows(store, conn, sorted({rid for _, rid in usages}), tenant_id)
    out: dict[str, str] = {}
    resolved: set[str] = set()
    unresolved_self: set[str] = set()
    for sid, rid in usages:
        grant = grant_for(sid, rid, rows.get(rid))
        if grant.session_ref:
            out.setdefault(grant.session_ref, str(grant.worker_id))
            logger.debug("D4-recording-first: usage %s/%s resolved session=%s as worker=%s",
                         sid, rid, grant.session_ref, grant.worker_id)
            if grant.self_owned:
                resolved.add(sid)
        elif grant.self_owned:
            unresolved_self.add(sid)
    used = {sid for sid, _ in usages}
    fallback = {w for w in worker_ids
                if (w not in used or w in unresolved_self) and w not in resolved}
    return out, fallback


def _fetch_worker_ids(definition: Any) -> set[str]:
    """The fetch WORKER ids a definition needs at run time, from BOTH channels the
    manual path binds (``routes_runs._bind_run_sessions``):

      * capability-based per-portal fetch workers — each ``fetch.cqt/bi/einvoice``
        capability the definition declares, resolved to its worker via the registry
        (``find_by_capability``); and
      * browser-recording fetch workers — ``browser_recording_worker_ids`` (their login
        session is bound at CAPTURE, so they carry no capability in the wizard).

    Returns the union. The worker registry is lazily bootstrapped (the scheduled-run
    activity runs in a worker that may not have registered the finance roster yet).

    ``fetch.portal_api`` (HR-07b R-5) is left out ON PURPOSE: that read is chosen per
    (owner, portal) — :func:`own_portal_session_key` — never per worker, so a worker-keyed
    service pick here could hand a scheduled firing another person's or another portal's
    session to probe (the same reason a cross-skill recording usage never falls back)."""
    registry = _worker_registry()
    worker_ids: set[str] = set(browser_recording_worker_ids(definition))
    for capability in definition_fetch_capabilities(definition) - {PORTAL_API_CAPABILITY}:
        for spec in registry.find_by_capability(capability):
            worker_ids.add(str(spec.worker_id))
    return worker_ids


def _worker_registry() -> Any:
    """The process worker registry, finance roster bootstrapped when still empty."""
    from .workers.registry import worker_registry
    from .workers.bootstrap_finance import register_finance_workers

    if not worker_registry.list_all():
        register_finance_workers(worker_registry)
    return worker_registry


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

    with store._conn() as c:
        # Priority 1: recording → session_ref, per recording usage (R-11).
        out, fallback = _recording_first_bindings(store, c, definition, tenant_id, worker_ids)
        for worker_id in sorted(fallback):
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

    with store._conn() as c:
        # Priority 1: recording → session_ref, per recording usage (R-11).
        out, fallback = _recording_first_bindings(store, c, definition, tenant_id, worker_ids)
        for worker_id in sorted(fallback):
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


def _own_session_sql(*, require_bound: bool, source_system: str | None,
                     entity: str | None) -> str:
    """SELECT of ``owner``'s newest usable personal login session for ``worker_id``.

    Placeholders, in order: worker_id, tenant_id, owner, MACHINE_KEY_PREFIXES, then
    source_system / entity when given. ``require_bound`` = only a session already bound to
    the worker (what the runtime may read); otherwise any CAPTURED session on the portal,
    bound sessions first (what run start may bind — owner-authorized, it IS the owner)."""
    join = "JOIN" if require_bound else "LEFT JOIN"
    sql = (f"SELECT s.key FROM sessions s {join} session_worker_binding b "
           "ON b.session_key = s.key AND b.worker_id = ? "
           "WHERE s.tenant_id = ? AND s.actor = ? AND COALESCE(s.revoked, FALSE) = FALSE "
           "AND (s.expires_at IS NULL OR s.expires_at > NOW()) "
           "AND split_part(s.key, ':', 1) || ':' <> ALL(?) ")
    if not require_bound:
        sql += "AND s.status = 'captured' "
    if source_system:
        sql += "AND s.source_system = ? "
    if entity:
        sql += "AND s.entity = ? "
    return sql + "ORDER BY b.bound_at DESC NULLS LAST, s.created_at DESC LIMIT 1"


def runner_session_for_worker(
    store, *, worker_id: str | None, tenant_id: str | None, on_behalf_of: str | None,
    mapped_key: str | None = None, require_bound: bool = True,
    same_portal_only: bool = False,
) -> str | None:
    """The login session a fetch step must read for the person the run acts for (#490).

    BYOT O-5 (spec ``v3-teach-byot``: "dùng phiên của chính người chạy … đăng nhập xong
    chạy tiếp"). ``mapped_key`` is the run-start choice (``_session_worker_map``) — for a
    browser recording that is the TEACHER's ``skill_recordings.session_ref``
    (:func:`browser_recording_bindings`), which the vault refuses for anyone else. Kept
    when it is readable for this run (owned by ``on_behalf_of``, or an owner-delegated
    ``service_eligible`` binding); otherwise the runner's OWN newest live session on the
    same portal (+ entity) replaces it. Nothing of the runner's ⇒ ``mapped_key`` unchanged,
    so the read is refused and the shift parks ``awaiting_login`` (resolvable) — never a
    widening: the vault still checks binding + owner on whatever is chosen here.

    Called on EVERY dispatch (``recording_fetch.resolve_browser_recording_fetch_data``),
    so a shift resumed after its person logged in re-resolves to that login — the
    run-start map is frozen in the workflow inputs and was never re-read (the #490 bug).
    ``same_portal_only`` (R-11, a cross-skill recording usage): substitute only on the
    mapped session's portal — never "the runner's newest session for this worker", which
    for a worker shared by several usages may be another portal's login.
    """
    if not (worker_id and tenant_id) or not all(
            hasattr(store, n) for n in ("_conn", "_fetchone")):
        return mapped_key  # lightweight unit/test adapters carry no session rows
    from .session_vault import MACHINE_KEY_PREFIXES

    with store._conn() as c:  # noqa: SLF001 - runtime store boundary
        meta = None
        if mapped_key:
            meta = store._fetchone(  # noqa: SLF001
                c, "SELECT s.actor, s.source_system, s.entity, "
                   "COALESCE(b.service_eligible, FALSE) AS service_eligible "
                   "FROM sessions s LEFT JOIN session_worker_binding b "
                   "ON b.session_key = s.key AND b.worker_id = ? "
                   "WHERE s.key = ? AND s.tenant_id = ?",
                (worker_id, mapped_key, tenant_id))
            meta = dict(meta) if meta else None
            if meta and (meta.get("service_eligible")
                         or (on_behalf_of and meta.get("actor") == on_behalf_of)):
                return mapped_key
        source_system = (meta or {}).get("source_system") or None
        entity = (meta or {}).get("entity") or None
        if not on_behalf_of or (
                (same_portal_only or not require_bound) and not source_system):
            return mapped_key  # an unbound pick needs the portal it must match
        params: list[Any] = [worker_id, tenant_id, on_behalf_of, MACHINE_KEY_PREFIXES]
        params += [v for v in (source_system, entity) if v]
        row = store._fetchone(  # noqa: SLF001
            c, _own_session_sql(require_bound=require_bound, source_system=source_system,
                                entity=entity), tuple(params))
    own = dict(row)["key"] if row else None
    if own and own != mapped_key:
        logger.info("BYOT: worker=%s reads %s's own session %s instead of %s",
                    worker_id, on_behalf_of, own, mapped_key)
    return own or mapped_key


def own_portal_session_key(store, *, worker_id: str, tenant_id: str, owner: str,
                           source_system: str, require_bound: bool = False) -> str | None:
    """``owner``'s newest usable login session of portal ``source_system`` (HR-07b AD-8).

    The ONE pick for a ``fetch.portal_api`` read, shared by run start (binds it), both
    session gates (probe it) and the activity (reads it, re-picked every call): tenant-
    scoped, the owner's own personal, captured, non-revoked, unexpired session, sessions
    already bound to ``worker_id`` first (:func:`_own_session_sql`). Never another
    person's session — nothing of the owner's ⇒ ``None`` (refused / ``awaiting_login``).
    ``require_bound`` (the scheduled lane, which never binds) = only a session already
    bound to ``worker_id`` (``JOIN``, not ``LEFT JOIN``). A store without a connection
    (unit adapters) carries no session rows ⇒ ``None``."""
    if not (worker_id and tenant_id and owner and source_system) or not all(
            hasattr(store, n) for n in ("_conn", "_fetchone")):
        return None
    from .session_vault import MACHINE_KEY_PREFIXES

    with store._conn() as c:  # noqa: SLF001 - runtime store boundary
        row = store._fetchone(  # noqa: SLF001
            c, _own_session_sql(require_bound=require_bound, source_system=source_system,
                                entity=None),
            (worker_id, tenant_id, owner, MACHINE_KEY_PREFIXES, source_system))
    return dict(row)["key"] if row else None


def owner_portal_sessions(store, definition: Any, inputs: dict | None, *,
                          tenant_id: str | None, owner: str | None,
                          require_bound: bool = False) -> list[dict]:
    """Each portal-session need of THIS submission (guard-aware) with the fetch worker of
    its capability (registry) and ``owner``'s own session key — ``session_key`` is
    ``None`` when the owner has none (or no worker serves the capability: fail-loud at the
    gate, never a silent pass). ``require_bound`` passes through to
    :func:`own_portal_session_key`. ``[]`` when the definition reads no portal as runner.
    Shape: ``{"source_system", "capability", "op_id", "worker_id", "session_key"}``."""
    needs = portal_session_needs_for_inputs(definition, inputs or {})
    if not needs:
        return []
    registry = _worker_registry()
    out: list[dict] = []
    for need in needs:
        specs = registry.find_by_capability(need["capability"])
        worker_id = str(specs[0].worker_id) if specs else None
        if worker_id is None:
            logger.warning("no fetch worker for capability %s (portal %s)",
                           need["capability"], need["source_system"])
        key = own_portal_session_key(
            store, worker_id=worker_id or "", tenant_id=tenant_id or "", owner=owner or "",
            source_system=need["source_system"], require_bound=require_bound,
        ) if worker_id else None
        out.append({**need, "worker_id": worker_id, "session_key": key})
    return out
