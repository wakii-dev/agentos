"""Idle live-recording GC reaper (spec browser-record-multiuser-isolation, T-8).

A background task (started in the app lifespan) that periodically reaps idle live
recording sessions: it marks them via ``recording_live_store.gc_idle`` (atomic,
no double-reap), tears down any in-process BrowserSession this pod still holds (which
closes the pooled browser context), and removes the registry row so the per-tenant
cap count stays accurate (R-8). No-op when isolation is OFF — there are no pool
sessions to reap. Best-effort: a bad pass logs and the loop continues.

The happy-path cleanup (user clicks Stop, or the /stream WS disconnects) already
tears the session down + deregisters inline. This reaper is the BACKSTOP for sessions
that were started but whose WS never connected, or whose owning pod went away.
"""
from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger("agentops.api.recording_gc")

DEFAULT_INTERVAL_SECONDS = 60


async def reaper_loop(interval_seconds: int = DEFAULT_INTERVAL_SECONDS) -> None:
    """Reap idle sessions every ``interval_seconds`` until cancelled."""
    while True:
        try:
            await asyncio.sleep(interval_seconds)
            await reap_once()
        except asyncio.CancelledError:
            return
        except Exception:  # noqa: BLE001 - one bad pass must not kill the reaper
            logger.warning("recording GC pass failed", exc_info=True)


async def reap_once() -> int:
    """Run one reap pass. Returns the number of sessions reaped (0 when OFF)."""
    from ..runtime.browser_pool_client import is_pooled
    if not is_pooled():
        return 0  # isolation OFF → no pool sessions exist
    from .config import settings
    from ..runtime import recording_live_store as live
    from . import routes_recording as rr

    store = rr._get_store()
    idle = int(getattr(settings, "recording_idle_timeout_seconds", 600) or 600)
    reaped = live.gc_idle(store, idle_seconds=idle)
    for row in reaped:
        rid = row["recording_id"]
        rec = rr._active_recordings.pop(rid, None)
        if rec:
            try:
                await rec["session"].close()
            except Exception:  # noqa: BLE001 - teardown best-effort
                pass
        try:
            live.close(store, rid)
        except Exception:  # noqa: BLE001
            pass
    if reaped:
        logger.info("recording GC reaped %d idle session(s)", len(reaped))

    # R-2 orphan sweep (spec browser-pool-preprod-enable §D-2): gc_idle flips rows
    # to 'closing' then relies on the loop above to close() them. If a prior reaper
    # pass (or the whole pod) died between the flip and the close(), the row is
    # stuck 'closing' forever — gc_idle only ever scans 'active'. Sweep those long-
    # 'closing' rows so the registry self-heals. Best-effort: a bad sweep must not
    # break the idle GC the pass already did.
    stale = int(getattr(settings, "recording_closing_stale_seconds", 300) or 300)
    try:
        orphans = live.sweep_orphan_closing(store, stale_seconds=stale)
    except Exception:  # noqa: BLE001 - orphan sweep is best-effort
        logger.warning("recording GC orphan sweep failed", exc_info=True)
        orphans = []
    if orphans:
        logger.info("recording GC swept %d orphan 'closing' session(s)", len(orphans))
    return len(reaped) + len(orphans)
