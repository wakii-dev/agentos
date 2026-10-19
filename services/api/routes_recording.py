"""Worker Browser Recordings — /skills/*/recordings/* routes.

Extracted from app.py: recording studio (start, stop, list, get, test-run,
update, detect, rerecord, versions, rollback, diff, stream WS).
"""

from __future__ import annotations

import asyncio
import json
import logging
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket

from .auth import Principal, require_permission
from .config import DEV_AUTH, settings, self_pod_addr
from ._recording_shared import (RecordingStartBody, ensure_reused_session_alive,
                                ensure_skill_row as _ensure_skill_row, ws_authenticate)
from ._owner_proxy import is_proxied
from ._recording_owner_control import (maybe_proxy_control_to_owner as _maybe_proxy_control_to_owner)
from ._ws_ticket import resolve_ws_principal
from ..runtime.session_identity import (
    SessionLane, persist_session_identity, resolve_session_identity)

logger = logging.getLogger("agentos.api.routes_recording")

router = APIRouter(prefix="/skills", tags=["recordings"])

# Shared in-process state. Kept HERE (not in _recording_shared) because tests +
# the live-capture WS reference these module attributes directly, and the
# SessionVault singleton must be single-sourced. routes_recording_library imports
# _get_store/_get_vault/_vault_tenant from this module.
_active_recordings: dict[str, dict] = {}


def _legacy_recording_scope() -> bool:
    """Route-only dependency: v1 can never opt into provisional-key access."""
    return False


def _get_store():
    from .app import get_store

    return get_store()


_vault_instance = None


def _get_vault():
    """Process-wide SessionVault singleton (mirrors routes_sessions) — one
    instance so bind/unbind/read share state (in prod via Postgres; in tests the
    in-memory double must be shared across calls within a request flow)."""
    global _vault_instance
    if _vault_instance is None:
        from ..runtime.session_vault import SessionVault

        _vault_instance = SessionVault()
    return _vault_instance


def _vault_tenant(p: Principal) -> str:
    from .auth import tenant_of

    return tenant_of(p)


def _deregister_live(recording_id: str) -> None:
    """Remove a live-session registry row on stop/discard/cleanup (spec T-6/T-8).
    Pooled-only (no-op when isolation is OFF), idempotent, best-effort — a registry
    hiccup must never fail teardown."""
    try:
        from ..runtime.browser_pool_client import is_pooled

        if not is_pooled():
            return
        from ..runtime import recording_live_store as _live

        _live.close(_get_store(), recording_id)
    except Exception:  # noqa: BLE001 - deregister is best-effort
        logger.warning("recording_live deregister failed (rec=%s)", recording_id, exc_info=True)


def _success_pattern_for_url(target_url: str | None, *, tenant_id: str) -> str | None:
    """Resolve the login ``success_pattern`` for ``target_url`` from the portal
    catalog OF ``tenant_id``, matched by host. Returns None when no catalogued portal
    matches (the
    recording then captures no session — the legacy behaviour), but every portal in
    ``portal_catalog`` now auto-captures its login session. Generic: no per-portal
    branching — a new portal needs only a catalog row, no code change."""
    if not target_url:
        return None
    try:
        from urllib.parse import urlparse

        host = (urlparse(target_url).hostname or "").lower().lstrip(".")
        if not host:
            return None
        for portal in _get_vault().list_portals(tenant_id=tenant_id):
            phost = (urlparse(portal.get("login_url") or "").hostname or "").lower().lstrip(".")
            pat = portal.get("success_pattern")
            if not phost or not pat:
                continue
            if host == phost or host.endswith("." + phost) or phost.endswith("." + host):
                return pat
    except Exception:  # noqa: BLE001 - catalog lookup is best-effort; never block a recording
        logger.warning("success_pattern catalog lookup failed for %s", target_url, exc_info=True)
    return None


# ── Endpoints (live capture/replay lifecycle) ────────────────────────────────
# Library endpoints (list/get/test-run/update/detect/versioning) → routes_recording_library.py


@router.post("/{skill_id}/recordings/start")
async def recording_start(
    skill_id: str,
    body: RecordingStartBody,
    p: Principal = Depends(require_permission("recording.manage")),
    *,
    allow_provisional: bool = Depends(_legacy_recording_scope),
) -> dict:
    """Start a browser recording session for a skill."""
    from .auth import make_dev_token
    from ..runtime.browser_session import BrowserSession, BrowserNavigationError
    from ..runtime.recording_engine import BrowserRecorder

    store = _get_store()
    tid = _vault_tenant(p)
    source_key = (body.source_key or "").strip() or None
    provisional = bool(allow_provisional is True and source_key and body.team_session_id)
    if source_key and not provisional:
        raise HTTPException(400, "source_key requires the v2 provisional recording flow")
    if allow_provisional is True and (bool(source_key) != bool(body.team_session_id)):
        raise HTTPException(400, "source_key and team_session_id must be provided together")
    if provisional and (source_key != skill_id or len(source_key) > 120):
        raise HTTPException(400, "provisional route key must equal a source_key of at most 120 characters")
    if provisional:
        from ._teams_helpers import _require_session
        from .teams_session_store import get_teams_session_store
        _require_session(
            body.team_session_id, tid, get_teams_session_store(), actor=p.username,
        )

    # PHASE 0 (pre per-session-pod isolation): browser recording runs IN-PROCESS on
    # the single API event loop (live CDP screencast + input injection), so two
    # concurrent recordings contend on that one loop and FREEZE each other. Cap the
    # number of simultaneous recordings — a request over the cap gets a clean 429
    # instead of degrading every in-flight session. (Mirrors the replay/test-run cap;
    # Phase 1 = one pod per recording removes the contention and lifts this cap.)
    # When browser isolation is ON (spec browser-record-multiuser-isolation), the
    # browser runs on the pool — the single-event-loop contention that forced the
    # GLOBAL cap of 1 is gone, so the limit becomes PER-TENANT (counted from the live
    # registry, not the in-process dict). Flag OFF keeps the exact PHASE-0 behaviour.
    # When isolation is ON the browser runs on the pool, so the limit is PER-TENANT
    # and admitted ATOMICALLY below (after the ids are minted) — the global cap=1 here
    # applies only to the legacy in-process path (flag OFF, unchanged PHASE-0).
    from ..runtime.browser_pool_client import is_pooled, pool_endpoint

    _pooled = is_pooled()
    if not _pooled and len(_active_recordings) >= settings.max_concurrent_recordings:
        raise HTTPException(
            429,
            {
                "error": "RECORDING_BUSY",
                "message": (
                    "Đang có phiên ghi trình duyệt khác chạy. Hệ thống giới hạn số phiên "
                    "ghi đồng thời để tránh xung đột — vui lòng thử lại khi phiên hiện tại "
                    "kết thúc."
                ),
            },
        )

    # Legacy v1 remains skill-owned.  The v2 provisional lane deliberately does
    # not manufacture a placeholder skill: proposal is the sole skill factory.
    #
    # v3 FK retarget: ``skill_recordings.skill_id`` references ``skills(id)`` (v2
    # referenced ``agents(agent_id)``  naming-ignore: v2 FK target), so this lane must
    # create the SKILL parent as
    # well as the roster worker — the worker row is what
    # ``session_worker_binding``/the vault bind against, the skill row is what the
    # recording hangs off. Both are idempotent placeholders for the v1 lane only.
    if not provisional:
        with store._conn() as c:
            row = store._fetchone(c, "SELECT worker_id FROM workers WHERE worker_id=%s", (skill_id,))
            if not row:
                store._exec(
                    c,
                    """
                    -- No skill-type column in v3 (OQ-22 / ADR-0058 §6); the v2 value
                    -- 'fetch' is now derived from the worker's capability links.
                    INSERT INTO workers (worker_id, display_name, config_json, status)
                    VALUES (%s, %s, '{}', 'active')
                    ON CONFLICT (worker_id) DO NOTHING
                """,
                    (skill_id, skill_id.replace("_", " ").title()),
                )
            _ensure_skill_row(store, c, skill_id=skill_id, tenant_id=tid)
            c.connection.commit()

    recording_id = f"rec_{uuid4().hex[:12]}"
    session_id = f"sess_{uuid4().hex[:12]}"

    # Atomic per-tenant admission for the pooled path (T-10 review P2): a
    # tenant-scoped advisory lock makes count+insert one transaction so two
    # concurrent starts can't both pass the cap. The row is rolled back below if the
    # browser fails to start. (Inserts BEFORE the browser launch — the cap is honoured
    # before any pool resource is consumed.)
    if _pooled:
        from ..runtime import recording_live_store as _live

        if not _live.try_admit(
            store,
            recording_id=recording_id,
            session_id=session_id,
            skill_id=skill_id,
            tenant_id=tid,
            owner=p.username,
            kind="record",
            cap=settings.max_recordings_per_tenant,
            owner_pod=self_pod_addr(),
        ):
            raise HTTPException(
                429,
                {
                    "error": "RECORDING_BUSY",
                    "message": (
                        "Bạn đã đạt số phiên ghi trình duyệt đồng thời cho phép. Vui lòng "
                        "kết thúc một phiên đang chạy rồi thử lại."
                    ),
                },
            )

    # R-07: inject a captured login session if referenced. Owner-checked read
    # (Stage 1) — the caller can only reuse their own captured session.
    storage_state = None
    if body.session_ref:
        _vault = _get_vault()
        # TD-0163: probe the REUSED session for liveness BEFORE recording against it.
        # A dead/expired capture would land the recording on a login page (silent-wrong:
        # it records login steps, not the authenticated fetch). Fail loud on DEAD; an
        # UNKNOWN verdict degrades to resolvable (teaching proceeds). Reuses the ONE keyed
        # probe producer via the shared helper.
        await ensure_reused_session_alive(_vault, body.session_ref, tenant_id=tid)
        try:
            blob = _vault.get(
                body.session_ref,
                actor=p.username,
                roles=p.roles,
                task_id=recording_id,
                action="read",
                tenant_id=tid,
                caller_kind=p.kind,
                caller_worker_id=p.worker_id,
                is_admin=p.is_admin,
            )
        except PermissionError as exc:
            raise HTTPException(403, {"error": "SESSION_FORBIDDEN", "message": str(exc)})
        # R-02/R-03 bind-on-capture: teaching this skill with this session means
        # the skill runtime must be able to read it at replay time. Bind now so
        # the service-principal session read (3B) is authorized.
        if not provisional:
            # Roster-side binding (``session_worker_binding.worker_id``): the path id
            # is this recording's skill, which v2 and v3 both use as the bound
            # identity for the teaching session (one value, two roles — OQ-1).
            _vault.bind_worker(body.session_ref, skill_id, bound_by=p.username)
        store.audit(
            event_type="session.bound",
            actor=p.username,
            payload={"session_ref": body.session_ref, "skill_id": skill_id},
        )
        if blob:
            try:
                from services.runtime.session_vault import decode_session_blob
                from services.runtime.session_state import extract_storage_state, has_state

                # FULL storage_state (cookies + localStorage/origins) — shared extractor
                # so the recording browser lands authenticated for SPA portals too.
                ss = extract_storage_state(decode_session_blob(blob))
                storage_state = ss if has_state(ss) else None
            except Exception:
                storage_state = None

    # Auto-capture the LOGIN SESSION the user establishes DURING teaching (the default,
    # encouraged path: body.session_ref empty → "đăng nhập trong lúc ghi"). Without this the
    # authenticated state was recorded only as STEPS, never persisted as a session, so every
    # taught recording was born session_ref=NULL → its test-run replayed UN-authenticated and
    # died at the first post-login selector → no green test_result → the Mode-B fetch was
    # forever "Mô phỏng". Mirrors the proven WS-capture pattern (routes_sessions._persist_capture):
    # when ``success_pattern`` matches, persist the captured state to the vault under THIS
    # recording's session_id + bind it to the skill, and stamp it on the active recording so
    # ``recording_stop`` writes a real session_ref. Only for the live-login case — an explicit
    # body.session_ref is used as-is (no re-capture). Best-effort: a capture failure must not
    # crash the recording (it just stays session-less, which the test-run gate then surfaces).
    async def _on_recording_captured(state: dict) -> None:
        try:
            from .routes_sessions import _jwt_ttl_seconds, _default_session_name

            blob = json.dumps(state).encode()
            _vault = _get_vault()
            _vault.put(
                session_id,
                blob,
                actor=p.username,
                ttl_seconds=_jwt_ttl_seconds(state),
                tenant_id=tid,
            )
            if not provisional:
                _vault.bind_worker(session_id, skill_id, bound_by=p.username)
            rec = _active_recordings.get(recording_id)
            if rec is not None and not rec.get("session_ref"):
                rec["session_ref"] = session_id

            # T3 (R-01/R-04): set source_system + a meaningful name so the session is
            # never "unknown". Resolve portal from catalog by target_url host, then
            # build name using the shared helper (DRY — same SoT as session_start).
            # Resolve portal by matching target_url against portal catalog
            _portal_row: dict | None = None
            _source_system: str | None = None
            try:
                from urllib.parse import urlparse as _urlparse
                _host = (_urlparse(body.target_url or "").hostname or "").lower().lstrip(".")
                for _p in _vault.list_portals(tenant_id=tid):
                    _phost = (_urlparse(_p.get("login_url") or "").hostname or "").lower().lstrip(".")
                    if _phost and (_host == _phost or _host.endswith("." + _phost) or _phost.endswith("." + _host)):
                        _portal_row = _p
                        _source_system = _p.get("source_system")
                        break
            except Exception:  # noqa: BLE001 - best-effort portal resolution
                pass

            # context_label: team draft name (if wizard) else skill display_name
            _context_label: str | None = None
            if body.team_session_id:
                # TD-0085: read the draft NAME through the tenant-scoped OWNER accessor
                # (TeamsSessionStore.get_scoped) instead of a second raw ``team_sessions``
                # SELECT here — the owner is the single reader/writer of that table. A
                # cross-tenant / missing draft returns None (clean best-effort miss); a
                # genuine infra failure is NOT swallowed here — it propagates to the
                # outer capture best-effort handler, which logs it with context.
                from .teams_session_store import get_teams_session_store

                _ts_blob = get_teams_session_store().get_scoped(body.team_session_id, tid)
                if _ts_blob:
                    _context_label = (_ts_blob.get("name") or "").strip() or None
            if not _context_label:
                try:
                    with store._conn() as _c:
                        _ag_row = store._fetchone(
                            _c, "SELECT display_name FROM workers WHERE worker_id=%s", (skill_id,)
                        )
                    if _ag_row:
                        _context_label = (store._row(_ag_row) or {}).get("display_name") or None
                except Exception:  # noqa: BLE001 - best-effort
                    pass

            _session_name = _default_session_name(
                _source_system or "",
                portal_display_name=(_portal_row or {}).get("display_name") or None,
                context_label=_context_label,
            )
            # MR394 package 2B: persist the SERVER-resolved probe identity via the ONE
            # shared writer (source_system → no "Unknown" tile R-04; navigated target →
            # provenance ``captured``; VALIDATED non-empty pattern). An unresolvable
            # policy is NOT written — the probe reports a resolvable unknown instead.
            _identity = resolve_session_identity(
                _vault, lane=SessionLane.RECORDING, tenant_id=tid,
                source_system=_source_system, target_url=body.target_url)
            persist_session_identity(_vault, session_id, _identity, tenant_id=tid,
                                     base_meta={"name": _session_name}, status="captured")

            store.audit(
                event_type="recording.session_captured",
                actor=p.username,
                payload={
                    "session_ref": session_id,
                    "recording_id": recording_id,
                    "skill_id": skill_id,
                },
            )
            logger.info(
                "recording auto-captured login session (rec=%s skill=%s)", recording_id, skill_id
            )
        except Exception:  # noqa: BLE001 - capture is best-effort; never crash the recording
            logger.warning("recording auto-capture failed (rec=%s)", recording_id, exc_info=True)

    # Partial-failure rollback (T-10 review P3): if start/recorder.start raises after
    # the browser (esp. a POOLED context) is up, close it + roll back the admission
    # so we never leak a pool context the GC can't see.
    # Auto-derive the login success_pattern from the portal catalog when the client
    # didn't send one — matched by the target_url host. Without a success_pattern the
    # BrowserSession never arms its framenavigated listener, so the login session is
    # never auto-captured → the recording is born session_ref=NULL → its test-run / run
    # replays un-authenticated and dies at the first post-login selector. Generic.
    effective_success_pattern = body.success_pattern or _success_pattern_for_url(
        body.target_url, tenant_id=tid
    )

    session = BrowserSession(
        session_id,
        on_captured=(_on_recording_captured if not body.session_ref else None),
    )
    try:
        await session.start(
            body.target_url, success_pattern=effective_success_pattern, storage_state=storage_state
        )
        recorder = BrowserRecorder(
            session._page, recording_id=recording_id, tenant_id=tid, worker_id=skill_id
        )
        await recorder.start()
    except BrowserNavigationError as exc:
        # The target URL never loaded (invalid URL / unreachable). Close + roll back
        # the atomic admission, then FAIL LOUD with an actionable message — the FE
        # renders it instead of leaving the user on a silent blank/"stuck" browser.
        try:
            await session.close()
        except Exception:  # noqa: BLE001 - teardown best-effort
            pass
        _deregister_live(recording_id)
        raise HTTPException(
            422,
            {
                "error": "NAVIGATION_FAILED",
                "message": (
                    f"Không mở được trang: {exc.reason}. Kiểm tra lại URL — phải bắt "
                    "đầu bằng http:// hoặc https:// và là địa chỉ hợp lệ, truy cập được — rồi thử lại."
                ),
            },
        )
    except Exception:
        try:
            await session.close()
        except Exception:  # noqa: BLE001 - teardown best-effort
            pass
        _deregister_live(recording_id)  # roll back the atomic admission
        raise

    _active_recordings[recording_id] = {
        "session": session,
        "recorder": recorder,
        "skill_id": skill_id,
        "tenant_id": tid,
        "session_ref": body.session_ref,
        "team_session_id": body.team_session_id,
        "source_key": source_key,
        "target_url": body.target_url,
        "route_key": skill_id,
        "provisional": provisional,
    }

    # The live row was INSERTed by try_admit (atomic cap). Now record which pool
    # endpoint holds it (sticky routing + observability). Best-effort.
    if _pooled:
        from ..runtime import recording_live_store as _live

        try:
            _live.set_routing(
                store,
                recording_id,
                pool_endpoint=pool_endpoint(),
                context_ref=None,
                owner_pod=self_pod_addr(),
            )
        except Exception:  # noqa: BLE001 - routing note is best-effort
            logger.warning(
                "recording_live set_routing failed (rec=%s)", recording_id, exc_info=True
            )

    token = make_dev_token(p.username) if DEV_AUTH else None
    # Base-RELATIVE route (no "/api" prefix, no host): the FE derives the host/scheme
    # from its runtime-configured WS base (lib/runtimeConfig.buildWsUrl) so a multi-pod /
    # split-domain deploy connects to the right service instead of location.host.
    ws_url = f"/skills/{skill_id}/recordings/{recording_id}/stream"
    if token:
        ws_url += f"?token={token}"

    store.audit(
        event_type="recording.started",
        actor=p.username,
        payload={"recording_id": recording_id, "skill_id": skill_id},
    )
    response = {"recording_id": recording_id, "session_id": session_id, "ws_url": ws_url}
    if provisional:
        response["source_key"] = source_key
    return response


@router.post("/{skill_id}/recordings/{recording_id}/stop")
async def recording_stop(
    skill_id: str,
    recording_id: str,
    request: Request,
    p: Principal = Depends(require_permission("recording.manage")),
    *,
    allow_provisional: bool = Depends(_legacy_recording_scope),
) -> dict:
    """Stop recording and persist steps."""
    from ..runtime.smart_detection import detect_phases

    store = _get_store()
    tid = _vault_tenant(p)
    rec = _active_recordings.get(recording_id)
    if not rec:
        # Owner-pod routing: the live session may be owned by another replica —
        # forward the stop there (it holds the browser + recorder). Falls through
        # to 404 when no other pod owns it.
        proxied = await _maybe_proxy_control_to_owner(
            request, skill_id=skill_id, recording_id=recording_id, tid=tid, action="stop",
            allow_provisional=allow_provisional is True,
        )
        if proxied is not None:
            return proxied
        raise HTTPException(404, "active recording not found")
    if rec.get("provisional") and allow_provisional is not True:
        raise HTTPException(404, "active recording not found")
    # Scope by BOTH tenant AND the path skill_id (mirror of /discard): the row is
    # persisted under the path skill_id below, so a mismatched skill_id must 404
    # rather than let a same-tenant caller stop+persist another skill's recording.
    if rec["tenant_id"] != tid or rec.get("route_key", rec.get("skill_id")) != skill_id:
        raise HTTPException(404, "active recording not found")

    recorder = rec["recorder"]
    steps = await recorder.stop()
    steps = detect_phases(steps)

    with store._conn() as c:
        if rec.get("provisional"):
            vrow = store._fetchone(
                c, "SELECT COALESCE(MAX(version),0) AS mv FROM skill_recordings "
                   "WHERE tenant_id=%s AND team_session_id=%s AND source_key=%s",
                (tid, rec.get("team_session_id"), rec.get("source_key")),
            )
        else:
            vrow = store._fetchone(
                c, "SELECT COALESCE(MAX(version),0) AS mv FROM skill_recordings WHERE skill_id=%s",
                (skill_id,),
            )
        version = (dict(vrow).get("mv", 0) if vrow else 0) + 1
        store._exec(
            c,
            "INSERT INTO skill_recordings (id, skill_id, tenant_id, version, recorded_steps, recorded_at, recorded_by, status, session_ref, team_session_id, source_key, target_url) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                recording_id,
                None if rec.get("provisional") else skill_id,
                tid,
                version,
                store._json(steps),
                store._now(),
                p.username,
                "draft",
                rec.get("session_ref"),
                rec.get("team_session_id"),
                rec.get("source_key"),
                rec.get("target_url"),
            ),
        )

    session = rec["session"]
    await session.close()
    _active_recordings.pop(recording_id, None)
    _deregister_live(recording_id)

    # D4: write a draft-scoped binding so the team's trial run resolves the correct
    # session even before activation. Best-effort — failure leaves the legacy global
    # path as fallback.
    _team_sid = rec.get("team_session_id")
    _sess_ref = rec.get("session_ref")
    if _team_sid and (rec.get("provisional") or _sess_ref):
        try:
            from services.runtime.workflow_session_bindings import bind_draft_session

            bind_draft_session(
                store,
                team_session_id=_team_sid,
                tenant_id=tid,
                worker_id=None if rec.get("provisional") else skill_id,
                recording_id=recording_id,
                session_key=_sess_ref,
                source_key=rec.get("source_key"),
                target_url=rec.get("target_url"),
                bound_by=p.username,
                fail_loud=bool(rec.get("provisional")),
            )
        except Exception:
            logger.warning(
                "D4 bind_draft_session failed for team_session=%s skill=%s",
                _team_sid,
                skill_id,
                exc_info=True,
            )
            if rec.get("provisional"):
                raise

    store.audit(
        event_type="recording.stopped",
        actor=p.username,
        payload={"recording_id": recording_id, "skill_id": skill_id, "step_count": len(steps)},
    )
    return {
        "recording_id": recording_id,
        "version": version,
        "step_count": len(steps),
        "status": "draft",
    }


from .routes_recording_discard import (  # noqa: E402
    router as _discard_router,
    _maybe_unbind_recording_session,  # noqa: F401 - compatibility export
    recording_discard,  # noqa: F401 - compatibility export
)

router.include_router(_discard_router)

@router.websocket("/{skill_id}/recordings/{recording_id}/stream")
async def recording_stream_ws(
    skill_id: str,
    recording_id: str,
    ws: WebSocket,
    token: str | None = Query(None),
    ticket: str | None = Query(None),
    proxied: str | None = Query(None, alias="_proxied"),
    allow_provisional: bool = Depends(_legacy_recording_scope),
):
    """WebSocket for live recording — streams frames + step events.

    ``_proxied`` (owner-pod WS routing): set to ``1`` by a non-owning replica that
    has already reverse-proxied this connection to the owner (loop guard) — the owner
    pod must NOT proxy again on its own local miss."""
    # TD-0148 (additive): prefer a scoped ``?ticket=`` (stateless, owner-proxy-safe) else the legacy ``?token=`` JWT — same authorize() gate + close codes after.
    try:
        principal = resolve_ws_principal(ticket=ticket, token=token,
            scope=f"rec:{skill_id}:{recording_id}", jwt_authenticate=ws_authenticate)
        from .authz_evaluator import authorize
        if not authorize(principal, "recording.manage").allow:
            raise PermissionError("forbidden")
    except PermissionError:
        await ws.accept()
        await ws.close(code=4003, reason="forbidden")
        return
    except Exception:
        await ws.accept()
        await ws.close(code=4001, reason="unauthorized")
        return

    tid = _vault_tenant(principal)
    rec = _active_recordings.get(recording_id)
    if not rec:
        # R-2 graceful state-loss (spec browser-pool-preprod-enable §D-2): the
        # in-process _active_recordings dict is lost on api restart. A local miss
        # is therefore ambiguous — the recording may never have existed, OR it was
        # live before a restart and its pooled browser context is now gone (the
        # Playwright run-server closes a context when the api connection drops; it
        # CANNOT be re-attached, so resume is impossible). Disambiguate via the PG
        # live registry, which IS tenant-scoped (a cross-tenant id reads back None,
        # so the tenant-gate holds on this path too).
        #
        # P2-C over-delete guard: a local miss is "lost on restart" ONLY at
        # api replicas=1 (a single pod ⇒ a miss means the session is truly gone).
        # If api ever scales >1, a session live on pod-B keeps its registry row's
        # last_seen_at FRESH (the /stream handler heartbeats via _live.touch), and a
        # miss on pod-A must NOT delete pod-B's row. So gate the reap on STALENESS:
        # only a row whose heartbeat is older than the idle window (the SAME window
        # the GC reaps with) is treated as lost+reaped (4010). A recently-touched row
        # is genuinely live on another replica → return a soft "retry" (4012, FE
        # reconnects) and leave the row intact. This preserves the verified
        # replicas=1 graceful-loss behavior (at replicas=1 there is no other pod
        # heartbeating, so the row IS stale within one idle window and still reaps).
        idle = int(getattr(settings, "recording_idle_timeout_seconds", 600) or 600)
        row = None
        try:
            from ..runtime import recording_live_store as _live

            row = _live.get_with_freshness(
                _get_store(),
                recording_id,
                tenant_id=tid,
                idle_seconds=idle,
            )
        except Exception:  # noqa: BLE001 - a registry hiccup must degrade to the
            # unchanged 4004, never worse (e.g. SQLite has no live table).
            logger.warning(
                "recording_live registry lookup failed (rec=%s)", recording_id, exc_info=True
            )
            row = None
        if row:
            if not row.get("stale"):
                # Fresh heartbeat ⇒ the session is live on the OWNING api replica.
                # Owner-pod WS routing (recording-owner-pod-ws-routing): reverse-proxy
                # this WS straight to the pod holding the (non-re-attachable) pooled
                # browser context, instead of bouncing the FE with a 4012 retry that
                # (under ClientIP affinity) just lands on this same pod again → loop.
                owner = (row.get("owner_pod") or "").strip()
                self_addr = self_pod_addr()
                if owner and owner != self_addr and not is_proxied(proxied):
                    from ._owner_proxy import proxy_ws_to_owner, OwnerUnreachable

                    prefix = "/v2/setup/workers" if allow_provisional is True else "/skills"
                    path = f"{prefix}/{skill_id}/recordings/{recording_id}/stream"
                    try:
                        await proxy_ws_to_owner(ws, owner, path=path, token=token, ticket=ticket)
                        return
                    except OwnerUnreachable:
                        # Owner gone/wedged → cannot resume (context bound to it). GC
                        # the orphan row and tell the FE to re-record (4010), never hang.
                        try:
                            _live.close(_get_store(), recording_id)
                        except Exception:  # noqa: BLE001 - orphan GC best-effort
                            logger.warning(
                                "recording_live orphan close failed (rec=%s)",
                                recording_id,
                                exc_info=True,
                            )
                        await ws.accept()
                        await ws.close(code=4010, reason="owner unreachable - re-record")
                        return
                if owner and owner == self_addr:
                    # The session was OURS but is gone from this pod's memory (crash /
                    # restart). Retrying would land here again (affinity) and miss again
                    # → a 4012 loop. The pooled context is unrecoverable → reap + 4010.
                    try:
                        _live.close(_get_store(), recording_id)
                    except Exception:  # noqa: BLE001 - orphan GC best-effort
                        logger.warning(
                            "recording_live orphan close failed (rec=%s)",
                            recording_id,
                            exc_info=True,
                        )
                    await ws.accept()
                    await ws.close(code=4010, reason="session lost - re-record")
                    return
                # No owner info (legacy row) OR already proxied once (loop guard): keep
                # the prior soft-retry contract — a reconnect may land on the owner.
                await ws.accept()
                await ws.close(code=4012, reason="session on another replica - retry")
                return
            # Stale row: the session existed pre-restart → context gone → GC the
            # orphan row so it stops counting against the per-tenant cap, then tell
            # the FE clearly (close code 4010 is the FE contract → "re-record" banner,
            # not a silent no-browser). Do NOT attempt to resume — it is impossible.
            # (_live is already imported above — no re-import.)
            try:
                _live.close(_get_store(), recording_id)
            except Exception:  # noqa: BLE001 - orphan GC is best-effort
                logger.warning(
                    "recording_live orphan close failed (rec=%s)", recording_id, exc_info=True
                )
            await ws.accept()
            await ws.close(code=4010, reason="session lost on restart - re-record")
            return
        await ws.accept()
        await ws.close(code=4004, reason="recording not found")
        return

    if rec.get("provisional") and allow_provisional is not True:
        await ws.accept()
        await ws.close(code=4004, reason="recording not found")
        return
    if rec.get("route_key", rec.get("skill_id")) != skill_id:
        await ws.accept()
        await ws.close(code=4004, reason="recording not found")
        return

    if rec["tenant_id"] != tid:
        await ws.accept()
        await ws.close(code=4003, reason="forbidden")
        return

    await ws.accept()
    session = rec["session"]
    recorder = rec["recorder"]

    # Push each captured step to the client via the recorder's on_step hook.
    # NOTE: do NOT reassign recorder._on_js_step here — that method is already
    # bound into the page via expose_function() at /start time, so reassigning
    # it has no effect on what the in-page JS callback invokes. The on_step
    # hook is called from inside the recorder's own append path instead.
    async def _send_step(step: dict) -> None:
        try:
            await ws.send_text(json.dumps({"type": "step", "step": step}))
        except Exception:
            pass

    recorder.on_step = _send_step

    # Heartbeat the live registry (pooled only) so the idle-GC reaper (T-8) never
    # reaps a long but ACTIVE recording. Cancelled in the finally when the WS ends.
    async def _touch_loop():
        from ..runtime.browser_pool_client import is_pooled

        if not is_pooled():
            return
        from ..runtime import recording_live_store as _live

        try:
            while True:
                _live.touch(_get_store(), recording_id)
                await asyncio.sleep(30)
        except asyncio.CancelledError:
            return
        except Exception:  # noqa: BLE001 - heartbeat is best-effort
            return

    from ..runtime.browser_session import ws_keepalive

    from ._browser_ws import relay_input_loop  # shared input relay (forwards select_open)

    touch_task = asyncio.create_task(_touch_loop())
    try:
        await asyncio.gather(
            session.stream_frames(ws), relay_input_loop(session, ws), ws_keepalive(ws)
        )
    except Exception:
        pass
    finally:
        touch_task.cancel()
        try:
            await touch_task
        except (asyncio.CancelledError, Exception):
            pass
        recorder.on_step = None
        if not session._streaming:
            try:
                await session.close()
            except Exception:
                pass
            _active_recordings.pop(recording_id, None)
            _deregister_live(recording_id)
