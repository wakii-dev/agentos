"""Device housekeeping reaper (TD-0481) — the caller the three device sweeps lacked.

``devices/pairings.expire_overdue`` (issued → expired past deadline),
``devices/jobs.expire_overdue`` (live job past ``timeout_at`` → degraded) and
``devices/denylist.purge_expired`` (drop inert deny rows) each spell their one
transition, but nothing ever called them outside tests, so the roster and the jobs
table only converged when a request happened to touch a row.

Modelled on :mod:`services.api.recording_gc`: a background task started in the app
lifespan, best-effort, a failing sweep logs and the next one still runs. Correctness
never depends on it — ``pairings.consume`` refuses an overdue token in SQL,
``jobs.job_lifecycle`` degrades an overdue job on every attempt/poll and
``denylist.is_denied`` ignores expired rows — so this is a backstop that keeps the
tables honest for readers (rosters, dashboards), not a security gate.

It also hosts the 30-day retention of the two live-stream logs
(``teach_session_events``, ``run_stream_events`` — spec teach-recorded-workflow-e2e
D-14): the one periodic task the API already runs, rather than a second scheduler.

Tenant iteration: the two tenant-scoped sweeps run once per tenant from
``tenant_registry.list_tenants(active_only=False)`` (an inactive tenant's overdue
rows still need settling); the denylist purge is global (a kid is globally unique).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

from prometheus_client import Counter

logger = logging.getLogger("agentos.api.devices_gc")

DEFAULT_INTERVAL_SECONDS = 300

DEVICES_GC_ROWS = Counter(
    "agentos_devices_gc_rows_total",
    "Rows settled by the device housekeeping reaper",
    # pairings_expired | jobs_degraded | denylist_purged | session_probes |
    # teach_events_purged | run_stream_purged
    ["sweep"],
)
DEVICES_GC_PASSES = Counter(
    "agentos_devices_gc_passes_total",
    "Device housekeeping reaper passes",
    ["outcome"],  # ok | partial (at least one sweep failed)
)
DEVICES_GC_ERRORS = Counter(
    "agentos_devices_gc_errors_total",
    "Device housekeeping sweeps that raised",
    ["sweep"],
)


def _get_store():
    from .app import get_store
    return get_store()


def _tenant_ids() -> list[str]:
    from ..runtime.tenant_registry import list_tenants
    return [str(t["slug"]) for t in list_tenants(active_only=False) if t.get("slug")]


def _run_sweep(store: Any, name: str, sweep: Callable[[Any], int]) -> bool:
    """One sweep in its own transaction; ``False`` (logged + counted) when it raised."""
    try:
        with store._conn() as connection:
            count = int(sweep(connection) or 0)
    except Exception:  # noqa: BLE001 — one failing sweep must not stop the others
        logger.warning("devices GC sweep %s failed", name, exc_info=True)
        DEVICES_GC_ERRORS.labels(sweep=name).inc()
        return False
    if count:
        DEVICES_GC_ROWS.labels(sweep=name.split(":", 1)[0]).inc(count)
    return True


def reap_once(store: Any | None = None, tenant_ids: list[str] | None = None) -> dict:
    """Run every device sweep once. Returns ``{"ok": bool, "failed": [names]}``."""
    from ..runtime import run_stream_events, teach_events
    from ..runtime.devices import denylist, jobs, pairings
    from ..runtime.session_scheduled_gate import probe_upcoming_firings

    store = store if store is not None else _get_store()
    tenants = tenant_ids if tenant_ids is not None else _tenant_ids()
    sweeps: list[tuple[str, Callable[[Any], int]]] = []
    for tid in tenants:
        sweeps.append((f"pairings_expired:{tid}",
                       lambda c, t=tid: pairings.expire_overdue(store, c, tenant_id=t)))
        sweeps.append((f"jobs_degraded:{tid}",
                       lambda c, t=tid: jobs.expire_overdue(store, c, tenant_id=t)))
    sweeps.append(("denylist_purged", lambda c: denylist.purge_expired(store, c)))
    # Spec teach-recorded-workflow-e2e R-13: check machine logins ahead of every firing
    # inside its tenant's lead time (manages its own transactions — the notices read
    # committed probe rows).
    sweeps.append(("session_probes",   # the reaper's tenant scope (review DEV-6 / R-1)
                   lambda _c: probe_upcoming_firings(store, tenant_ids=tenant_ids)))
    # Spec teach-recorded-workflow-e2e D-14: the two live-stream logs keep 30 days
    # (review NE-3 — the purge existed but nothing ran it). Global: by created_at.
    sweeps.append(("teach_events_purged", teach_events.purge_expired))
    sweeps.append(("run_stream_purged", run_stream_events.purge_expired))
    failed = [name for name, sweep in sweeps if not _run_sweep(store, name, sweep)]
    DEVICES_GC_PASSES.labels(outcome="partial" if failed else "ok").inc()
    return {"ok": not failed, "failed": failed}


async def reaper_loop(interval_seconds: int = DEFAULT_INTERVAL_SECONDS) -> None:
    """Run :func:`reap_once` every ``interval_seconds`` until cancelled."""
    while True:
        try:
            await asyncio.sleep(interval_seconds)
            await asyncio.to_thread(reap_once)
        except asyncio.CancelledError:
            return
        except Exception:  # noqa: BLE001 — one bad pass (e.g. tenant list) must not kill the loop
            logger.warning("devices GC pass failed", exc_info=True)


__all__ = ["DEFAULT_INTERVAL_SECONDS", "reap_once", "reaper_loop"]
