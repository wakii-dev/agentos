"""One sweep of expired approvals, run by the API's reconciler loop (spec
approvals-pagination-expiry R-2).

``runtime.approval_expiry.expire_overdue`` ends each run whose pending approval passed its
deadline (run ``cancelled`` + approvals ``cancelled`` by ``system:expired``, one
transaction); this module then cancels the durable workflow of each such run through the
SAME helper the «Huỷ» route uses (``_run_lifecycle_service.cancel_durable_workflow``). A
Temporal failure is logged: the DB already says ``cancelled`` and the ``/decide`` gate
refuses the closed card, so nothing is silently decided.
"""
from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)


async def sweep_expired_approvals(store: Any,
                                  get_client: Callable[[], Awaitable[Any]]) -> list[str]:
    """Expire overdue approvals; → the run ids ended. Never raises (a backstop loop)."""
    from services.runtime.approval_expiry import expire_overdue

    try:
        ended = expire_overdue(store)
    except Exception as exc:  # noqa: BLE001 — the sweep is a backstop, never fatal
        logger.warning("approval expiry sweep failed: %s", exc)
        return []
    if not ended:
        return []
    try:
        client = await get_client()
    except Exception as exc:  # noqa: BLE001 — Temporal down: the DB state already holds
        logger.warning("approval expiry: Temporal unreachable (%s); %d run(s) not cancelled "
                       "there", exc, len(ended))
        return ended
    if client is None:
        return ended
    from ._run_lifecycle_service import cancel_durable_workflow

    for run_id in ended:
        try:
            await cancel_durable_workflow(client, run_id)
        except Exception as exc:  # noqa: BLE001 — one run must not stop the others
            logger.warning("approval expiry: cancel of workflow %s failed: %s", run_id, exc)
    return ended


async def run_backstops(app_mod: Any, *, stale_seconds: int) -> None:
    """The reconciler loop's DB backstops, in order: the stale-run reaper (orphaned
    NON-terminal runs failed; their G-8 alerts go to a background thread), then the
    approval-expiry sweep. ``app_mod`` (the app module) is read lazily — its store and
    Temporal client — so an app without one only skips that backstop. Never raises."""
    from services.runtime import run_failure_alert

    store = getattr(app_mod, "_store", None)
    try:
        run_failure_alert.alert_reaped(store.reap_stale_runs(stale_seconds=stale_seconds))
    except Exception as exc:  # noqa: BLE001 — reaper is a backstop, never fatal
        logger.warning("stale-run reaper failed: %s", exc)
    get_client = getattr(app_mod, "_get_temporal_client", None)
    if store is not None and get_client is not None:
        await sweep_expired_approvals(store, get_client)


__all__ = ["run_backstops", "sweep_expired_approvals"]
