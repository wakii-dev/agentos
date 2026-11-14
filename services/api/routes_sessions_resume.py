"""Post-login resume — "this person logged in, so un-park THEIR shifts".

Split out of ``routes_sessions`` for the 400-LOC route budget (rules.md §6.2); the
capture route keeps a single call. Spec: ``docs/specs/v3-teach-byot.html`` O-5 —
*"đăng nhập xong chạy tiếp"*.

Layering: the DB half (find the waits, complete the inbox task, un-park the run)
lives in ``runtime.session_resume``; this module is the API half, because signal
TRANSPORT belongs to the layer that owns the Temporal client and its no-wedge
recovery (``app._signal_workflow_approve``) — the runtime never imports the API.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("agentos.api.routes_sessions_resume")


async def resume_shifts_awaiting_login(
    store, *, tenant_id: str, actor: str, source_system: str, session_key: str,
    session_owner: str | None = None,
) -> list[str]:
    """Clear this person's login waits and signal each parked run to continue.

    A step that could not read the runner's own login session parked the shift in
    ``awaiting_login`` with a "Cần đăng nhập <hệ thống>" task in the existing work
    inbox (``session_resume.park_login_wait``). A capture is the moment that condition
    stops being true, so every wait that named THIS person on THIS portal is cleared
    and its run's durable workflow is signalled to re-dispatch the step it stopped on.

    Scope is the BYOT rule restated on the resume side: only waits whose ``assignee``
    is this actor, in this tenant, for this ``source_system``. Somebody else logging
    in must never resume a run that needs this person's session.

    ``actor`` MUST be the AUTHENTICATED caller, not the session row's ``actor``. The
    two still differ after the O-4 ownership gate, because ``POST /sessions/{id}/capture``
    is owner-OR-**admin**: an admin may capture onto a row they do not own (before O-4 ANY
    tenant peer with ``sessions.manage`` could, which is the hole that gate closed). Keyed
    on the row's owner, an admin's capture would clear the owner's login waits and restart
    the owner's parked shifts, which would then read a session carrying somebody else's
    cookies: exactly the cross-person credential use O-5 exists to prevent. Keyed on the
    caller, the worst case is a wait cleared while the session still belongs to someone
    else — the next fetch is refused by the vault and the shift simply parks again, which
    is resolvable.

    Transport reuses the EXISTING ``approve`` signal channel via
    ``app._signal_workflow_approve`` (SignalWithStart: delivers to the running
    execution and heals a lost handle) with the namespaced ``login:<run_id>`` key from
    ``session_resume.login_wait_key`` — no second signal path, no new client.

    Best-effort per run and NEVER fatal to the capture: the login itself succeeded, a
    still-parked run stays resolvable (re-run, or the wait times out with an honest
    cause), and raising here would throw away the login the user just performed.
    Returns the run ids actually resumed.

    #490 — "đăng nhập xong chạy tiếp" WITH THIS LOGIN: before the signal, the captured
    session is bound to the fetch worker the parked step names (``human_tasks.worker_id``),
    so the re-dispatched step can read it (``session_binding_resolver.
    runner_session_for_worker`` re-resolves the run's session on every dispatch). The bind
    is owner-authorized exactly like run-start's (``_run_start_service.bind_run_sessions``):
    only when the session's OWNER is the caller the wait names — an admin capturing onto
    someone else's row binds nothing. No bind ⇒ the step reads the old session, the vault
    refuses again and the shift parks again: resolvable, never another person's login.
    """
    from ..runtime.session_resume import (
        login_signal_payload,
        pending_login_waits,
        resolve_login_wait,
    )

    resumed: list[str] = []
    if not actor:
        return resumed
    try:
        waits = pending_login_waits(store, tenant_id=tenant_id, assignee=actor,
                                    source_system=source_system or None)
    except Exception as exc:  # noqa: BLE001 — see docstring: never fail the capture
        logger.warning("login-wait lookup failed (actor=%s system=%s): %s",
                       actor, source_system, exc)
        return resumed
    for wait in waits:
        run_id = wait.get("run_id") or ""
        try:
            # Bind BEFORE clearing: a failed bind leaves the wait pending (resolvable by
            # the next login) instead of a cleared wait whose step re-reads the old session.
            if session_key and session_owner == actor and wait.get("worker_id"):
                _bind_login_to_waiting_step(store, session_key, wait, actor=actor,
                                            tenant_id=tenant_id)
            cleared = await resolve_login_wait(
                store, wait["id"], run_id=run_id, resolved_by=actor,
                session_key=session_key)
            if not cleared:
                # Another capture won the race and already cleared this wait; its
                # signal is in flight, so sending a second one would be noise.
                continue
            await _signal_run_login_ready(
                run_id, payload=login_signal_payload(
                    run_id, resolved_by=actor, task_id=wait["id"],
                    source_system=source_system))
            resumed.append(run_id)
        except Exception as exc:  # noqa: BLE001 — one stuck run must not block the rest
            logger.warning("could not resume run %s after login by %s: %s",
                           run_id, actor, exc)
    return resumed


async def resume_session_waits(store, *, tenant_id: str | None, actor: str,
                               token: str | None) -> list[str]:
    """Spec mcp-aegis-jira-confluence review P1-1: ``actor`` just presented a LIVE bearer
    (``GET /auth/me`` — the BFF calls it with the fresh token on every sign-in, the Portal on
    load). A step parked on that person's expired session (``mcp_person_session``) gets the
    fresh bearer in exactly the slot it reads, then resumes through
    :func:`resume_shifts_awaiting_login` — the same post-login path, keyed on the caller.
    Best-effort and never fatal to the caller: the sign-in stands either way.

    Spec cross-tenant-staff R-6 / R-11: the person signs in to their HOME tenant only, so the
    waits of every tenant they hold a live grant for are refilled + resumed too (each still
    re-checks the grant, ``refill_waits(home_tenant=…)``)."""
    from ..runtime.tools.mcp_person_session import refill_waits
    from .routes_sessions import _get_vault

    if not actor or not token or not tenant_id:
        return []
    resumed: list[str] = []
    for tenant in _tenants_of(store, actor, home=tenant_id):
        try:
            with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
                sources = refill_waits(store, conn, _get_vault(), tenant_id=tenant,
                                       person=actor, token=token, home_tenant=tenant_id)
        except Exception as exc:  # noqa: BLE001 — see docstring: never fail the sign-in
            logger.warning("session-wait refill failed (actor=%s tenant=%s): %s", actor,
                           tenant, type(exc).__name__)
            continue
        for source in sources:
            resumed += await resume_shifts_awaiting_login(
                store, tenant_id=tenant, actor=actor, source_system=source, session_key="")
    return resumed


def _tenants_of(store, actor: str, *, home: str) -> list[str]:
    """``[home]`` + the tenants ``actor`` holds a live cross-tenant grant for (read now).
    A failed read degrades to ``[home]`` (logged) — the home waits still resume."""
    from ..runtime.workers.cross_tenant_staff import target_tenants

    try:
        with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
            others = target_tenants(conn, person_sub=actor)
    except Exception as exc:  # noqa: BLE001 — never fail the sign-in / registration
        logger.warning("cross-tenant grant lookup failed (actor=%s): %s", actor,
                       type(exc).__name__)
        others = []
    return [home] + [t for t in others if t != home]


async def wake_revoked_waits(store, *, tenant_id: str, person: str, revoked_by: str) -> list[str]:
    """Spec cross-tenant-staff R-4 / AD-2: ``person``'s grant for ``tenant_id`` was just
    revoked. Every run of that tenant parked waiting for THAT person is woken through the
    SAME resume path (``resolve_login_wait`` + the ``approve``-channel signal); the
    re-dispatched step then fails with the "đã bị gỡ quyền" sentence from the identity
    layer (``mcp_person_pat_home``) — this route never invents the error. Waits of other
    people in the same run are untouched. Best-effort per run; returns the runs woken."""
    from ..runtime.session_resume import (
        login_signal_payload, pending_login_waits, resolve_login_wait)

    woken: list[str] = []
    for wait in pending_login_waits(store, tenant_id=tenant_id, assignee=person):
        run_id = wait.get("run_id") or ""
        try:
            if not await resolve_login_wait(store, wait["id"], run_id=run_id,
                                            resolved_by=revoked_by, session_key=""):
                continue
            await _signal_run_login_ready(run_id, payload=login_signal_payload(
                run_id, resolved_by=revoked_by, task_id=wait["id"],
                source_system=str(wait.get("source_system") or "")))
            woken.append(run_id)
        except Exception as exc:  # noqa: BLE001 — one stuck run must not block the rest
            logger.warning("could not wake run %s after revoke: %s", run_id,
                           type(exc).__name__)
    return woken


def _bind_login_to_waiting_step(store, session_key: str, wait: dict, *, actor: str,
                                tenant_id: str) -> None:
    """Owner-authorized bind of ``actor``'s fresh login to the parked step's worker (#490).

    The ONE binding writer (``SessionVault.bind_worker``, newest-wins ``bound_at``) — the
    runtime never self-binds. Audited as ``session.bound`` like the run-start bind."""
    from .routes_sessions import _get_vault

    worker_id = wait["worker_id"]
    _get_vault().bind_worker(session_key, worker_id, bound_by=actor)
    store.audit(actor=actor, run_id=wait.get("run_id") or None, event_type="session.bound",
                payload={"sessions": [session_key], "workers": [worker_id],
                         "reason": "login_resume", "task_id": wait.get("id")},
                tenant_id=tenant_id)


async def _signal_run_login_ready(run_id: str, *, payload: dict) -> None:
    """Deliver the resume signal to ``run_id``'s durable workflow.

    No Temporal client (dev / in-process executor) ⇒ nothing to resume: the
    in-process engine has no parked workflow to wake, so this is a logged no-op
    rather than an error. The inbox task and the run status have ALREADY been updated
    by the caller, so the person sees the login took effect either way.
    """
    from .app import _get_temporal_client, _signal_workflow_approve

    if not run_id:
        return
    client = await _get_temporal_client()
    if client is None:
        logger.info("no Temporal client — run %s not signalled (in-process engine)", run_id)
        return
    await _signal_workflow_approve(client, run_id, payload)


__all__ = ["resume_session_waits", "resume_shifts_awaiting_login", "wake_revoked_waits"]
