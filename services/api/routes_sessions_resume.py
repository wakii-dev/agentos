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
    Best-effort and never fatal to the caller: the sign-in stands either way."""
    from ..runtime.tools.mcp_person_session import refill_waits
    from .routes_sessions import _get_vault

    if not actor or not token or not tenant_id:
        return []
    try:
        with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
            sources = refill_waits(store, conn, _get_vault(), tenant_id=tenant_id,
                                   person=actor, token=token)
    except Exception as exc:  # noqa: BLE001 — see docstring: never fail the sign-in
        logger.warning("session-wait refill failed (actor=%s): %s", actor, type(exc).__name__)
        return []
    resumed: list[str] = []
    for source in sources:
        resumed += await resume_shifts_awaiting_login(
            store, tenant_id=tenant_id, actor=actor, source_system=source, session_key="")
    return resumed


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


__all__ = ["resume_session_waits", "resume_shifts_awaiting_login"]
