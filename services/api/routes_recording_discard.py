"""Discard lifecycle extracted from the live recording router."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request

from .auth import Principal, require_permission
from .routes_recording import (
    _active_recordings,
    _deregister_live,
    _get_store,
    _get_vault,
    _legacy_recording_scope,
    _vault_tenant,
)
from ._recording_owner_control import (
    maybe_proxy_control_to_owner as _maybe_proxy_control_to_owner,
)

logger = logging.getLogger("agentops.api.routes_recording")
router = APIRouter()

def _maybe_unbind_recording_session(
    store,
    vault,
    *,
    agent_id: str,
    session_ref: str | None,
    tenant_id: str,
    exclude_recording_id: str,
    actor: str,
) -> bool:
    """Unbind a session from an agent after a recording is discarded — but ONLY
    if no other recording still uses that session for the agent (R-02 bind-on-
    capture must be matched by unbind when the last consumer goes away).

    Bindings have two sources: this recording flow (bind-on-capture) and run-start
    (_bind_run_sessions, owner-authorized, R-03). We only unbind on behalf of the
    recording flow, and only when no recording (active or saved) for this
    (agent, session) remains. This may transiently remove a binding that a future
    run would want, but start_run re-binds idempotently (backfill-safe) at the
    next run, so a real use is never permanently broken. The runtime/service
    principal never reaches this path — only this human-authorized discard does."""
    if not session_ref:
        return False
    # Another in-flight recording for the same agent+session?
    for rid, rec in _active_recordings.items():
        if rid == exclude_recording_id:
            continue
        if rec.get("agent_id") == agent_id and rec.get("session_ref") == session_ref:
            return False
    # Another saved recording for the same agent+session?
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT 1 AS x FROM agent_recordings WHERE agent_id=%s AND session_ref=%s "
            "AND id<>%s AND tenant_id=%s LIMIT 1",
            (agent_id, session_ref, exclude_recording_id, tenant_id),
        )
    if row:
        return False
    vault.unbind_agent(session_ref, agent_id)
    store.audit(
        event_type="session.unbound",
        actor=actor,
        payload={"session_ref": session_ref, "agent_id": agent_id, "reason": "recording_discarded"},
    )
    return True


@router.post("/{agent_id}/recordings/{recording_id}/discard")
async def recording_discard(
    agent_id: str,
    recording_id: str,
    request: Request,
    p: Principal = Depends(require_permission("recording.manage")),
    *,
    allow_provisional: bool = Depends(_legacy_recording_scope),
) -> dict:
    """Discard a recording (abandon an in-flight capture OR delete a saved one)
    and clean up its session↔agent binding so a thrown-away draft never leaves
    the agent able to read that login session."""
    store = _get_store()
    tid = _vault_tenant(p)
    session_ref: str | None = None

    rec = _active_recordings.get(recording_id)
    if rec is not None:
        if rec.get("provisional") and allow_provisional is not True:
            raise HTTPException(404, "recording not found")
        # Scope by BOTH tenant AND the agent_id in the path: the unbind below
        # uses the path agent_id, so a mismatched agent_id must 404 rather than
        # tear down agent A's recording while leaving its (session,agent A)
        # binding dangling (the exact leak this route exists to prevent).
        if (rec.get("tenant_id") != tid
                or rec.get("route_key", rec.get("agent_id")) != agent_id):
            raise HTTPException(404, "recording not found")
        session_ref = rec.get("session_ref")
        # Best-effort teardown — never let a failed stop/close block the unbind.
        try:
            await rec["recorder"].stop()
        except Exception as exc:  # pragma: no cover - teardown best-effort
            logger.warning("discard: recorder stop failed (%s): %s", recording_id, exc)
        try:
            await rec["session"].close()
        except Exception as exc:  # pragma: no cover - teardown best-effort
            logger.warning("discard: session close failed (%s): %s", recording_id, exc)
        _active_recordings.pop(recording_id, None)
        _deregister_live(recording_id)
    else:
        # Owner-pod routing: an ACTIVE live session may be owned by another replica
        # (it has a live registry row carrying that pod's owner_pod). Forward the
        # discard there so the browser context is actually torn down. A SAVED
        # recording has no live row → returns None → fall through to the DB delete.
        proxied = await _maybe_proxy_control_to_owner(
            request, agent_id=agent_id, recording_id=recording_id, tid=tid, action="discard",
            allow_provisional=allow_provisional is True,
        )
        if proxied is not None:
            return proxied
        with store._conn() as c:
            if allow_provisional is True:
                row = store._fetchone(
                    c, "SELECT session_ref FROM agent_recordings WHERE id=%s "
                       "AND tenant_id=%s AND (agent_id=%s OR source_key=%s)",
                    (recording_id, tid, agent_id, agent_id),
                )
            else:
                row = store._fetchone(
                    c, "SELECT session_ref FROM agent_recordings "
                       "WHERE id=%s AND agent_id=%s AND tenant_id=%s",
                    (recording_id, agent_id, tid),
                )
            if not row:
                raise HTTPException(404, "recording not found")
            session_ref = dict(row).get("session_ref")
            store._exec(c, "DELETE FROM workflow_session_bindings WHERE recording_id=%s "
                           "AND tenant_id=%s AND scope='draft'", (recording_id, tid))
            store._exec(c, "DELETE FROM agent_recordings WHERE id=%s AND tenant_id=%s",
                        (recording_id, tid))

    unbound = _maybe_unbind_recording_session(
        store,
        _get_vault(),
        agent_id=agent_id,
        session_ref=session_ref,
        tenant_id=tid,
        exclude_recording_id=recording_id,
        actor=p.username,
    )
    store.audit(
        event_type="recording.discarded",
        actor=p.username,
        payload={"recording_id": recording_id, "agent_id": agent_id, "unbound": unbound},
    )
    return {"ok": True, "recording_id": recording_id, "unbound": unbound}
