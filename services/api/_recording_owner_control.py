"""Owner-pod HTTP routing for live recording control calls."""
from __future__ import annotations

from fastapi import HTTPException, Request

from .config import self_pod_addr
from ._owner_proxy import is_proxied

async def maybe_proxy_control_to_owner(
    request: Request, *, agent_id: str, recording_id: str, tid: str, action: str,
    allow_provisional: bool = False,
):
    """Owner-pod routing for the ``/stop`` and ``/discard`` control calls.

    On a local ``_active_recordings`` miss, an ACTIVE live session may be owned by a
    DIFFERENT api replica (its row in ``recording_sessions_live`` carries that pod's
    ``owner_pod``). Reverse-proxy the control call there so a stop/discard issued from
    a non-owning replica reaches the pod holding the browser context (instead of the
    cross-pod ``404`` this fixes). Dials the owner pod IP directly (bypass kube-proxy).

    Returns the owner's JSON body (caller returns it) when proxied, or ``None`` when no
    proxy applies — caller then runs its normal local path (404 for a stop, the DB
    delete for a discard of a SAVED recording, which has no live row). Raises
    ``HTTPException`` to propagate the owner's error status. Loop-guarded by
    ``_proxied`` + degrades to the local path if the owner is unreachable."""
    if is_proxied(request.query_params.get("_proxied")):
        return None
    try:
        from ..runtime.browser_pool_client import is_pooled

        if not is_pooled():
            return None
        from ..runtime import recording_live_store as _live

        from .app import get_store
        row = _live.get(get_store(), recording_id, tenant_id=tid)
    except Exception:  # noqa: BLE001 - registry hiccup → local path
        return None
    if not row:
        return None
    owner = (row.get("owner_pod") or "").strip()
    if not owner or owner == self_pod_addr():
        return None
    from ._owner_proxy import proxy_http_to_owner, OwnerUnreachable

    prefix = "/v2/setup/agents" if allow_provisional else "/v1/agents"
    path = f"{prefix}/{agent_id}/recordings/{recording_id}/{action}"
    try:
        status, body = await proxy_http_to_owner(
            owner,
            method="POST",
            path=path,
            authorization=request.headers.get("authorization"),
        )
    except OwnerUnreachable:
        return None  # owner gone → fall through to local path (404 / DB)
    if status >= 400:
        detail = body.get("detail", body) if isinstance(body, dict) else body
        raise HTTPException(status, detail)
    return body
